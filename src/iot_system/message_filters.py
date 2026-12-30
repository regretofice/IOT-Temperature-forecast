"""只筛选订阅台已经收到的消息，保持原始到达顺序。"""
from collections.abc import Collection

from .farm import BY_PAIR
from .mqtt_client import ReceivedRecord


def filter_messages(
    records: list[ReceivedRecord],
    metrics: Collection[str] = (),
    quality: str = "全部",
    query: str = "",
) -> list[ReceivedRecord]:
    needle = query.strip().casefold()
    visible = []
    for record in records:
        valid = record.valid and record.message is not None
        if quality != "全部" and valid != (quality == "有效"):
            continue
        # 格式异常的消息没有可用载荷，仍可按 MQTT 主题末段筛选。
        metric = record.message.metric if valid else record.topic.rsplit("/", 1)[-1]
        if metrics and metric not in metrics:
            continue
        if needle and needle not in record.topic.casefold():
            parts = record.topic.split("/")
            house = BY_PAIR.get((parts[1], parts[2])) if len(parts) == 4 else None
            if not house or needle not in house.label.casefold():
                continue
        visible.append(record)
    return visible
