"""Fetch Nielsen's published national terrestrial household weekly winners."""
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

SOURCE = 'https://www.nielsenkorea.co.kr/ratings/'
DATA_URL = ('https://www.nielsenkorea.co.kr/api/ratings.asp'
            '?ch_group=1&tag=weekly&market=1000&target=household&variable=rating&limit=20')
MAX_RESPONSE_BYTES = 262_144
OUTPUT = Path(__file__).resolve().parents[1] / 'data/weekly-ratings.json'
CHANNELS = {'KBS1': 'kbs1', 'KBS2': 'kbs2', 'MBC': 'mbc', 'SBS': 'sbs', 'EBS1': 'ebs1', 'EBS2': 'ebs2', 'EBS': 'ebs1'}


def parse(payload, today=None):
    today = today or datetime.now(ZoneInfo('Asia/Seoul')).date()
    if (not isinstance(payload, dict) or payload.get('success') is not True
            or payload.get('tab') != 'terrestrial-weekly'
            or payload.get('ch_group') != 1 or payload.get('market') != '전국'
            or payload.get('target') != 'household' or payload.get('variable') != 'rating'):
        raise ValueError('Expected national terrestrial weekly household ratings')
    period = re.fullmatch(r'(\d{4}-\d{2}-\d{2})\s*~\s*(\d{4}-\d{2}-\d{2})',
                          str(payload.get('date', '')))
    if not period:
        raise ValueError('Missing weekly reporting period')
    start, end = map(date.fromisoformat, period.groups())
    if end - start != timedelta(days=6) or start.weekday() != 0 or end >= today:
        raise ValueError('Reporting week must be a completed Monday–Sunday period')
    if payload.get('latest_weekly_raw') != f'{start:%Y%m%d}-{end:%Y%m%d}':
        raise ValueError('Response does not contain the latest published week')
    rows = payload.get('data')
    if not isinstance(rows, list) or len(rows) != 20:
        raise ValueError('Expected a complete Top 20 ranking')
    previous = 101.0
    previous_rank = 0
    winners = []
    per_channel = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Invalid ranking row')
        rank, channel, program, rating = (row.get(k) for k in ('rank', 'channel', 'program', 'value'))
        if (type(rank) is not int or not 1 <= rank <= 20 or rank < previous_rank
                or (previous_rank == 0 and rank != 1)
                or type(rating) not in (int, float) or not 0 < rating <= 100 or rating > previous
                or not isinstance(channel, str) or not channel.strip()
                or not isinstance(program, str) or not program.strip()):
            raise ValueError('Invalid ranking order, channel, program or rating')
        previous, previous_rank = rating, rank
        channel_id = CHANNELS.get(channel.replace(' ', ''))
        if not channel_id:
            if rank == 1:
                raise ValueError('Unrecognized winner channel')
            continue
        item = {'channel': channel, 'channelId': channel_id, 'program': program, 'rating': rating}
        best = per_channel.setdefault(channel_id, [])
        if not best or rating == best[0]['rating']:
            best.append(item)
        if rank == 1:
            winners.append(item)
    if any(w['rating'] != winners[0]['rating'] for w in winners):
        raise ValueError('Inconsistent joint first place')
    return {'periodStart': str(start), 'periodEnd': str(end), 'scope': '전국 지상파 · 가구 시청률',
            'sourceName': '닐슨코리아', 'sourceUrl': SOURCE, 'winners': winners,
            'channelWinners': [item for group in per_channel.values() for item in group]}


def main():
    request = Request(DATA_URL, headers={'User-Agent': 'Companda-OnAir/1.0', 'Cache-Control': 'no-cache'})
    with urlopen(request, timeout=30) as response:
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError('Nielsen response exceeds the size limit')
    data = parse(json.loads(raw))
    if OUTPUT.exists():
        old = json.loads(OUTPUT.read_text(encoding='utf-8'))
        if old['periodEnd'] > data['periodEnd']:
            raise ValueError('Refusing an older reporting period')
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Published weekly winners updated:', data['periodStart'], data['periodEnd'])


if __name__ == '__main__':
    main()
