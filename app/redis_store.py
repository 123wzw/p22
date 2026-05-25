import json
import time
import uuid
from contextlib import contextmanager
from typing import Dict, Iterable, List, Optional, Tuple

import redis
import geohash2

from app.config import settings


class GeoFenceStore:
    LOCK_PREFIX = "lock:geo:fence:"
    LOCK_TIMEOUT_MS = 5000
    LOCK_RETRY_DELAY = 0.05
    LOCK_MAX_RETRIES = 100

    def __init__(self, redis_url: str = settings.redis_url, geo_key: str = settings.redis_geo_key):
        self._client = redis.Redis.from_url(redis_url, decode_responses=True)
        self.geo_key = geo_key
        self.meta_key = f"{geo_key}:meta"

    @property
    def client(self) -> redis.Redis:
        return self._client

    def _fence_geo_key(self, fence_id: str) -> str:
        return f"{self.geo_key}:{fence_id}"

    def _lock_key(self, fence_id: str | None = None) -> str:
        suffix = fence_id if fence_id else "all"
        return f"{self.LOCK_PREFIX}{suffix}"

    @contextmanager
    def _acquire_lock(self, fence_id: str | None = None):
        lock_key = self._lock_key(fence_id)
        lock_value = str(uuid.uuid4())
        acquired = False
        try:
            for _ in range(self.LOCK_MAX_RETRIES):
                ok = self._client.set(
                    lock_key, lock_value, nx=True, px=self.LOCK_TIMEOUT_MS
                )
                if ok:
                    acquired = True
                    break
                time.sleep(self.LOCK_RETRY_DELAY)
            if not acquired:
                raise redis.exceptions.LockError(
                    f"无法获取 Redis 锁: {lock_key}"
                )
            yield
        finally:
            if acquired:
                lua_script = """
                if redis.call("GET", KEYS[1]) == ARGV[1] then
                    return redis.call("DEL", KEYS[1])
                else
                    return 0
                end
                """
                self._client.eval(lua_script, 1, lock_key, lock_value)

    def save_fence(self, fence_id: str, polygon: List[Tuple[float, float]]) -> List[str]:
        geo_key = self._fence_geo_key(fence_id)
        geohashes: List[str] = [
            geohash2.encode(lat, lng, precision=9) for lng, lat in polygon
        ]

        with self._acquire_lock(fence_id):
            pipe = self._client.pipeline(transaction=True)
            pipe.delete(geo_key)
            for idx, (lng, lat) in enumerate(polygon):
                member = f"v{idx}"
                pipe.geoadd(geo_key, (lng, lat, member))
            pipe.hset(
                self.meta_key,
                fence_id,
                json.dumps({"polygon": polygon, "geohashes": geohashes}, ensure_ascii=False),
            )
            pipe.execute()

        return geohashes

    def get_fence_polygon(self, fence_id: str) -> List[Tuple[float, float]]:
        raw = self._client.hget(self.meta_key, fence_id)
        if not raw:
            return []
        data = json.loads(raw)
        return [tuple(p) for p in data["polygon"]]

    def get_all_fences(self) -> Dict[str, List[Tuple[float, float]]]:
        raw_map = self._client.hgetall(self.meta_key)
        result: Dict[str, List[Tuple[float, float]]] = {}
        for fid, raw in raw_map.items():
            data = json.loads(raw)
            result[fid] = [tuple(p) for p in data["polygon"]]
        return result

    def list_fence_ids(self) -> List[str]:
        return self._client.hkeys(self.meta_key)

    def delete_fence(self, fence_id: str) -> None:
        geo_key = self._fence_geo_key(fence_id)
        with self._acquire_lock(fence_id):
            pipe = self._client.pipeline(transaction=True)
            pipe.delete(geo_key)
            pipe.hdel(self.meta_key, fence_id)
            pipe.execute()

    def batch_is_inside_any(
        self, lng: float, lat: float, fences: Dict[str, List[Tuple[float, float]]]
    ) -> Tuple[bool, Optional[str]]:
        for fid, polygon in fences.items():
            if polygon and self._point_in_polygon(lng, lat, polygon):
                return True, fid
        return False, None

    def detect_overlaps(
        self, new_polygon: List[Tuple[float, float]], exclude_fence_id: Optional[str] = None
    ) -> List[str]:
        existing = self.get_all_fences()
        overlapped: List[str] = []
        for fid, polygon in existing.items():
            if fid == exclude_fence_id:
                continue
            if self._polygons_overlap(new_polygon, polygon):
                overlapped.append(fid)
        return overlapped

    @classmethod
    def _polygons_overlap(
        cls,
        poly_a: List[Tuple[float, float]],
        poly_b: List[Tuple[float, float]],
    ) -> bool:
        if len(poly_a) < 3 or len(poly_b) < 3:
            return False

        for i in range(len(poly_a)):
            p1 = poly_a[i]
            p2 = poly_a[(i + 1) % len(poly_a)]
            for j in range(len(poly_b)):
                p3 = poly_b[j]
                p4 = poly_b[(j + 1) % len(poly_b)]
                if cls._segments_intersect(p1, p2, p3, p4):
                    return True

        for lng, lat in poly_a:
            if cls._point_in_polygon(lng, lat, poly_b):
                return True
        for lng, lat in poly_b:
            if cls._point_in_polygon(lng, lat, poly_a):
                return True

        return False

    @staticmethod
    def _segments_intersect(
        p1: Tuple[float, float],
        p2: Tuple[float, float],
        p3: Tuple[float, float],
        p4: Tuple[float, float],
    ) -> bool:
        def ccw(a: Tuple[float, float], b: Tuple[float, float], c: Tuple[float, float]) -> float:
            return (c[1] - a[1]) * (b[0] - a[0]) - (b[1] - a[1]) * (c[0] - a[0])

        d1 = ccw(p3, p4, p1)
        d2 = ccw(p3, p4, p2)
        d3 = ccw(p1, p2, p3)
        d4 = ccw(p1, p2, p4)

        if (d1 * d2 < 0) and (d3 * d4 < 0):
            return True

        def on_segment(a: Tuple[float, float], b: Tuple[float, float], c: Tuple[float, float]) -> bool:
            return (
                min(a[0], c[0]) <= b[0] <= max(a[0], c[0])
                and min(a[1], c[1]) <= b[1] <= max(a[1], c[1])
            )

        if d1 == 0 and on_segment(p3, p1, p4):
            return True
        if d2 == 0 and on_segment(p3, p2, p4):
            return True
        if d3 == 0 and on_segment(p1, p3, p2):
            return True
        if d4 == 0 and on_segment(p1, p4, p2):
            return True

        return False

    @staticmethod
    def _point_in_polygon(lng: float, lat: float, polygon: Iterable[Tuple[float, float]]) -> bool:
        polygon = list(polygon)
        n = len(polygon)
        if n < 3:
            return False

        inside = False
        j = n - 1
        for i in range(n):
            xi, yi = polygon[i]
            xj, yj = polygon[j]

            intersects = ((yi > lat) != (yj > lat)) and (
                lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
            )
            if intersects:
                inside = not inside
            j = i
        return inside
