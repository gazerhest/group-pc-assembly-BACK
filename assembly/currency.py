import json
import logging
from decimal import Decimal,ROUND_HALF_UP
from urllib.request import urlopen
from django.core.cache import cache

logger = logging.getLogger(__name__)
NBU_CACHE_KEY = 'nbu_usd_rate'
_CACHE_MISS = object()


def fetch_usd_rate_nbu():
    with urlopen('https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode=USD&json', timeout=5) as response:
        data = json.loads(response.read().decode('utf-8'))

    if not isinstance(data, list) or not data or not isinstance(data[0], dict) or 'rate' not in data[0]:
        raise ValueError('unexpected response from API')

    raw_rate = data[0]['rate']
    if raw_rate is None or isinstance(raw_rate, bool):
        raise ValueError('invalid rate value API')

    rate = Decimal(str(raw_rate))
    if rate <= 0:
        raise ValueError('exchange rate must be >0')
    return rate

def get_usd_to_uah_rate():
    cached = cache.get(NBU_CACHE_KEY, _CACHE_MISS) # is cache absolutely empty (even None is not here), then set marker object()
    if cached is not _CACHE_MISS:
        return cached
    try:
        rate = fetch_usd_rate_nbu()
        cache.set(NBU_CACHE_KEY, rate, timeout=43200) # success, returned rate value
        return rate
    except Exception as exc:
        logger.warning(f"Failed to fetch USD exchange rate from NBU API: {exc}")
        cache.set(NBU_CACHE_KEY, None, timeout=300) # if NBU lied down, cache setled as None
        return None

def convert_usd_to_uah(usd_amount):
    if usd_amount is None:
        return None

    rate = get_usd_to_uah_rate()
    if rate is None:
        return None

    return (Decimal(str(usd_amount)) * rate).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
