import hashlib
import json
import time
from functools import wraps

from app.core.config import config
from app.core.logger import logger
from typing import Dict,Any,Optional,Callable

try:
    import redis
    _redis_avaliable = True
except ImportError:
    _redis_avaliable = False
    logger.warning('redis 导入失败')

class RedisManager:
    """  redis缓存 """
    def __init__(self):
        self._client = None
        self._default_ttl = 300
        self._enabled = True
        self._prefix = "star:"
        self._memory_store : Dict[str,tuple] = {}


    @property
    def client(self):
        if self._client is None and _redis_avaliable and self._enabled:
            try :
                self._client = redis.from_url(
                    url = config.REDIS_URL,
                    decode_responses = True,
                    socket_connect_timeout = 2
                )
                self._client.ping()
                logger.info("Redis连接成功")
            except Exception as e:
                logger.error(f"Redis连接失败。错误为{e}")
                self._client = None
        return self._client


    def _make_key(self,key:str) -> str:
        return f"{self._prefix}{key}"


    def get(self,key:str) -> Optional[Any]:
        """先拿到key"""
        full_key = self._make_key(key)
        client = self.client

        if client:
            try:
                data = client.get(full_key)
                if data is None:
                    return None
                else:
                    return json.loads(data)
            except Exception as e:
                logger.error(f"redis获取数据失败:{e}")
                return self._memory_get(full_key)
        return self._memory_get(full_key)

    def invalidate_pattern(self, pattern: str) -> int:
        """按模式删除缓存"""
        count = 0
        full_pattern = self._make_key(pattern)

        client = self.client
        if client:
            try:
                cursor = 0
                while True:
                    cursor, keys = client.scan(cursor, match=full_pattern, count=100)
                    if keys:
                        client.delete(*keys)
                        count += len(keys)
                    if cursor == 0:
                        break
            except Exception as e:
                logger.warning(f"[Cache] 模式删除失败: {e}")

        return count


    def set(self,key:str,value:Any,ttl:Optional[int] = None) -> bool:
        full_key = self._make_key(key)
        if ttl is None:
            ttl = self._default_ttl
        client = self.client

        #数据序列化
        try:
            serized_data = json.dumps(value,ensure_ascii=False,default=str)
        except (TypeError,ValueError):
            serized_data = str(value)

        if client:
            try:
                client.setex(full_key,ttl,serized_data)
                return True
            except Exception as e:
                logger.warning(f"Redis SET 失败 : {e}")
                return self._memory_set(full_key,value,ttl)
        return self._memory_set(full_key,value,ttl)

    def delete(self,key:str) -> bool:
        full_key = self._make_key(key)
        client = self.client

        deleted = False
        if client:
            try:
                deleted = bool(client.delete(full_key))
            except Exception as e:
                logger.error(f"DELETE失败: {e}")
                return False
        self._memory_delete(full_key)
        return deleted



    def _memory_set(self,key:str,value:Any,ttl:int)->bool:
        expire_time = time.time() + ttl
        self._memory_store[key] = (value,expire_time)
        return True

    def _memory_get(self,key:str)->Any:
        if key not in self._memory_store:
            return None
        value,expire_time = self._memory_store[key]
        if expire_time and time.time() > expire_time:
            del self._memory_store[key]
            return None
        return value


    def _memory_delete(self,key:str):
        return self._memory_store.pop(key,None)

    def memoize(self, ttl: Optional[int] = None, key_func: Optional[Callable] = None):  # 传入的参数包括ttl和一个函数
        """缓存装饰器"""  # Callable代表可调用的参数，

        def decorator(func: Callable) -> Callable:
            @wraps(func)
            def wrapper(*args, **kwargs):
                if key_func:
                    cache_key = key_func(*args, **kwargs)
                else:
                    key_str = f"{func.__module__}.{func.__name__}"
                    arg_str = ":".join([str(a)[:50] for a in args])
                    kw_str = ":".join([f"{k}={str(v)[:30]}" for k, v in sorted(kwargs.items())])
                    hash_input = f"{key_str}|{arg_str}|{kw_str}"
                    cache_key = hashlib.md5(hash_input.encode()).hexdigest()

                cached = self.get(cache_key)
                if cached is not None:
                    logger.debug(f"[Cache] HIT: {func.__name__}")
                    return cached

                result = func(*args, **kwargs)
                self.set(cache_key, result, ttl=ttl)
                logger.debug(f"[Cache] MISS: {func.__name__}")
                return result

            return wrapper

        return decorator


if __name__ == '__main__':
    redis_manager = RedisManager()





