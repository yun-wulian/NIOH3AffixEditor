from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import json
from pathlib import Path
import re
import struct
import sys
import zlib

from inspect_capture_candidate import ProcessReader, hexdump, scan_exact_bytes


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


LOCALIZATION_NAME_PATTERN = re.compile(
    r"lang|locale|localiz|message|msg|text|word|chinese|schinese|tchinese|zh[_-]|cn[_-]",
    re.IGNORECASE,
)
LOCALIZATION_MARKUP_PATTERN = re.compile(
    r"\^[0-9A-Fa-f]{2}~(?:BUFF|DEBUFF)~|\^[0-9A-Fa-f]{2}~~"
)

MEMORY_TYPE_NAMES = {
    0x20000: "private",
    0x40000: "mapped",
    0x1000000: "image",
}

SIMPLIFIED_HINT_CHARS = set(
    "发伤敌击体为后复关门这与动进远无万东乐书买乱云产亲从们众会传优护报挡据"
    "损换挥敌数断旧时显晓术机杀杂权条来枪标树样档桥检欢残毕气汇汉汤沟没泪"
    "泽洁浅浊测济浓涛润涨温湾湿满滤灭灯灵灾炉炼烁烟烦烧热爱牵状独狭狮狱猫"
    "现环琐琼电画疗疮疯痈皱盐监盖盗着睁矫矿码砖砚础硕确礼祷祸离种积称稳穷"
    "窍窜窝窥竖竞笃笋笔笼筛筹签简篮类粮紧红纤约级纪纬纯纱纲纳纵纷纸纹纺"
    "线组细织结绕绘给络绝绞统绢绣继绩绪续绳维绵综绿缀缆缉缓编缘缚缝缠缨"
    "缩罢羁翘耸聋职联聪肃肠肤肾肿胀胁胆胜脸腾舰舱艰艳艺节芜苍苏范荐荚荟"
    "荡荣荤莺萝萧萨葱蒋蓝蔷蕴"
)
TRADITIONAL_HINT_CHARS = set(
    "發傷敵擊體為後復關門這與動進遠無萬東樂書買亂雲產親從們眾會傳優護報擋據"
    "損換揮數斷舊時顯曉術機殺雜權條來槍標樹樣檔橋檢歡殘畢氣匯漢湯溝沒淚"
    "澤潔淺濁測濟濃濤潤漲溫灣濕滿濾滅燈靈災爐煉爍煙煩燒熱愛牽狀獨狹獅獄貓"
    "現環瑣瓊電畫療瘡瘋癰皺鹽監蓋盜著睜矯礦碼磚硯礎碩確禮禱禍離種積稱穩窮"
    "竅竄窩窺豎競篤筍筆籠篩籌簽簡籃類糧緊紅纖約級紀緯純紗綱納縱紛紙紋紡"
    "線組細織結繞繪給絡絕絞統絹繡繼績緒續繩維綿綜綠綴纜緝緩編緣縛縫纏纓"
    "縮罷羈翹聳聾職聯聰肅腸膚腎腫脹脅膽勝臉騰艦艙艱艷藝節蕪蒼蘇範薦莢薈"
    "蕩榮葷鶯蘿蕭薩蔥蔣藍薔蘊"
)


@dataclass(frozen=True)
class LfmOrderFile:
    magic: str
    version: int
    source_name: str
    paths: tuple[str, ...]


@dataclass(frozen=True)
class LfmbEntry:
    offset: int
    uncompressed_size: int
    stored_size: int
    is_compressed: bool


def read_c_string(data: bytes, offset: int) -> str:
    if offset < 0 or offset >= len(data):
        raise ValueError(f"String offset 0x{offset:X} is outside the file")
    end = data.find(b"\0", offset)
    if end < 0:
        end = len(data)
    return data[offset:end].decode("ascii", errors="replace")


def read_lfm_order(path: Path) -> LfmOrderFile:
    data = path.read_bytes()
    if len(data) < 40:
        raise ValueError("File is smaller than the LFMO header")

    header = struct.unpack_from("<10I", data, 0)
    magic = struct.pack("<I", header[0]).decode("ascii", errors="replace")
    version = header[1]
    file_count = header[2]
    source_name_offset = header[9]

    entries_start = 40
    entries_end = entries_start + file_count * 12
    if entries_end > len(data):
        raise ValueError(
            f"Entry table exceeds file: count={file_count}, size=0x{len(data):X}"
        )

    paths: list[str] = []
    for index in range(file_count):
        _, _, string_offset = struct.unpack_from("<III", data, entries_start + index * 12)
        paths.append(read_c_string(data, string_offset))

    source_name = (
        read_c_string(data, source_name_offset)
        if 0 < source_name_offset < len(data)
        else ""
    )
    return LfmOrderFile(magic, version, source_name, tuple(paths))


def read_lfmb_entries(stream) -> tuple[str, tuple[LfmbEntry, ...]]:
    header = stream.read(32)
    if len(header) != 32:
        raise ValueError("File is smaller than the LFMB header")
    magic_raw, version, entry_count, archive_size, alignment = struct.unpack(
        "<IIqqq", header
    )
    magic = struct.pack("<I", magic_raw).decode("ascii", errors="replace")
    if magic != "LFMB":
        raise ValueError(f"Unexpected archive magic: {magic!r}")
    if entry_count < 0 or entry_count > 1_000_000:
        raise ValueError(f"Invalid entry count: {entry_count}")

    entries = []
    for _ in range(entry_count):
        entry_data = stream.read(32)
        if len(entry_data) != 32:
            raise ValueError("Truncated LFMB entry table")
        offset, uncompressed_size, stored_size, compressed = struct.unpack(
            "<qqqq", entry_data
        )
        entries.append(
            LfmbEntry(offset, uncompressed_size, stored_size, compressed == 1)
        )
    return magic, tuple(entries)


def decompress_assets_bin(data: bytes) -> bytes:
    chunk_offsets = []
    for offset in range(0, len(data) - 5, 16):
        uncompressed_size = struct.unpack_from("<I", data, offset)[0]
        if 0 < uncompressed_size <= 0x10000 and data[offset + 4 : offset + 6] == b"\x78\x9C":
            chunk_offsets.append(offset)

    output = bytearray()
    for index, offset in enumerate(chunk_offsets):
        next_offset = chunk_offsets[index + 1] if index + 1 < len(chunk_offsets) else len(data)
        expected_size = struct.unpack_from("<I", data, offset)[0]
        payload = data[offset + 4 : next_offset]
        chunk = bytearray()
        cursor = 0
        while len(chunk) < expected_size:
            stream_start = payload.find(b"\x78\x9C", cursor)
            if stream_start < 0:
                break
            decompressor = zlib.decompressobj()
            decoded = decompressor.decompress(payload[stream_start:])
            decoded += decompressor.flush()
            if not decoded:
                break
            chunk.extend(decoded)
            consumed = len(payload[stream_start:]) - len(decompressor.unused_data)
            cursor = stream_start + max(consumed, 2)

        output.extend(chunk)
    return bytes(output)


def discover_archives(archive_dir: Path, show_all: bool) -> int:
    summaries = []
    for order_path in sorted(archive_dir.glob("lfm_order_*.bin")):
        order = read_lfm_order(order_path)
        matches = [
            {"index": index, "path": path}
            for index, path in enumerate(order.paths)
            if show_all or LOCALIZATION_NAME_PATTERN.search(path)
        ]
        summaries.append(
            {
                "orderFile": order_path.name,
                "magic": order.magic,
                "version": order.version,
                "sourceName": order.source_name,
                "fileCount": len(order.paths),
                "matches": matches,
            }
        )

    print(json.dumps(summaries, ensure_ascii=False, indent=2))
    return 0


def scan_archives(archive_dir: Path, text: str, encodings: tuple[str, ...]) -> int:
    needles = [(encoding, text.encode(encoding)) for encoding in encodings]
    results = []
    entry_count = 0
    decoded_bytes = 0

    for archive_path in sorted(archive_dir.glob("archive_*.bin")):
        suffix = archive_path.stem.split("_")[-1]
        order_path = archive_dir / f"lfm_order_{suffix}.bin"
        order = read_lfm_order(order_path)

        with archive_path.open("rb") as stream:
            _, entries = read_lfmb_entries(stream)
            if len(entries) != len(order.paths):
                raise ValueError(
                    f"Entry/name count mismatch for {archive_path.name}: "
                    f"{len(entries)} vs {len(order.paths)}"
                )

            for index, entry in enumerate(entries):
                entry_count += 1
                stream.seek(entry.offset)
                stored = stream.read(entry.stored_size)
                if len(stored) != entry.stored_size:
                    raise ValueError(
                        f"Truncated entry {index} in {archive_path.name}"
                    )
                decoded = decompress_assets_bin(stored) if entry.is_compressed else stored
                decoded_bytes += len(decoded)

                matches = []
                for encoding, needle in needles:
                    position = decoded.find(needle)
                    if position >= 0:
                        prefix = decoded[max(0, position - 16) : position]
                        matches.append(
                            {
                                "encoding": encoding,
                                "offset": position,
                                "prefixHex": prefix.hex(" ").upper(),
                            }
                        )
                if matches:
                    results.append(
                        {
                            "archive": archive_path.name,
                            "entryIndex": index,
                            "contentPath": order.paths[index],
                            "compressed": entry.is_compressed,
                            "storedSize": entry.stored_size,
                            "decodedSize": len(decoded),
                            "matches": matches,
                        }
                    )

    print(
        json.dumps(
            {
                "archiveDir": str(archive_dir),
                "text": text,
                "scannedEntries": entry_count,
                "decodedBytes": decoded_bytes,
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def scan_archive_pair(
    archive_dir: Path,
    affix_id: int,
    localization_hash: int,
    radius: int,
) -> int:
    id_needles = {
        "u32": struct.pack("<I", affix_id & 0xFFFFFFFF),
    }
    if 0 <= affix_id <= 0xFFFF:
        id_needles["u16"] = struct.pack("<H", affix_id)
    hash_bytes = struct.pack("<I", localization_hash & 0xFFFFFFFF)

    results = []
    entry_count = 0
    decoded_bytes = 0
    for archive_path in sorted(archive_dir.glob("archive_*.bin")):
        suffix = archive_path.stem.split("_")[-1]
        order = read_lfm_order(archive_dir / f"lfm_order_{suffix}.bin")
        with archive_path.open("rb") as stream:
            _, entries = read_lfmb_entries(stream)
            for index, entry in enumerate(entries):
                entry_count += 1
                stream.seek(entry.offset)
                stored = stream.read(entry.stored_size)
                decoded = decompress_assets_bin(stored) if entry.is_compressed else stored
                decoded_bytes += len(decoded)

                hash_positions = []
                position = decoded.find(hash_bytes)
                while position >= 0:
                    hash_positions.append(position)
                    position = decoded.find(hash_bytes, position + 1)
                if not hash_positions:
                    continue

                for representation, id_bytes in id_needles.items():
                    id_position = decoded.find(id_bytes)
                    while id_position >= 0:
                        for hash_position in hash_positions:
                            relative = hash_position - id_position
                            if abs(relative) <= radius:
                                context_start = max(0, min(id_position, hash_position) - 32)
                                context_end = min(
                                    len(decoded),
                                    max(id_position + len(id_bytes), hash_position + 4) + 64,
                                )
                                results.append(
                                    {
                                        "archive": archive_path.name,
                                        "entryIndex": index,
                                        "contentPath": order.paths[index],
                                        "compressed": entry.is_compressed,
                                        "decodedSize": len(decoded),
                                        "idRepresentation": representation,
                                        "idOffset": id_position,
                                        "hashOffset": hash_position,
                                        "hashRelativeToId": relative,
                                        "contextHex": decoded[context_start:context_end].hex(" ").upper(),
                                    }
                                )
                        id_position = decoded.find(id_bytes, id_position + 1)

    print(
        json.dumps(
            {
                "archiveDir": str(archive_dir),
                "affixId": affix_id,
                "localizationHash": f"0x{localization_hash & 0xFFFFFFFF:08X}",
                "radius": radius,
                "scannedEntries": entry_count,
                "decodedBytes": decoded_bytes,
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def scan_archive_sequence(
    archive_dir: Path,
    values: tuple[int, ...],
    width: int,
) -> int:
    if width not in (2, 4):
        raise ValueError("Width must be 2 or 4")
    format_code = "<H" if width == 2 else "<I"
    mask = 0xFFFF if width == 2 else 0xFFFFFFFF
    needle = b"".join(struct.pack(format_code, value & mask) for value in values)

    results = []
    entry_count = 0
    decoded_bytes = 0
    for archive_path in sorted(archive_dir.glob("archive_*.bin")):
        suffix = archive_path.stem.split("_")[-1]
        order = read_lfm_order(archive_dir / f"lfm_order_{suffix}.bin")
        with archive_path.open("rb") as stream:
            _, entries = read_lfmb_entries(stream)
            for index, entry in enumerate(entries):
                entry_count += 1
                stream.seek(entry.offset)
                stored = stream.read(entry.stored_size)
                decoded = decompress_assets_bin(stored) if entry.is_compressed else stored
                decoded_bytes += len(decoded)
                position = decoded.find(needle)
                while position >= 0:
                    results.append(
                        {
                            "archive": archive_path.name,
                            "entryIndex": index,
                            "contentPath": order.paths[index],
                            "decodedSize": len(decoded),
                            "offset": position,
                        }
                    )
                    position = decoded.find(needle, position + 1)

    print(
        json.dumps(
            {
                "values": values,
                "width": width,
                "scannedEntries": entry_count,
                "decodedBytes": decoded_bytes,
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def rank_archive_id_coverage(
    archive_dir: Path,
    old_csv: Path,
    limit: int,
) -> int:
    import numpy as np

    old_ids = np.array(sorted(load_affix_ids(old_csv)), dtype=np.uint16)
    results = []
    entry_count = 0
    decoded_bytes = 0
    for archive_path in sorted(archive_dir.glob("archive_*.bin")):
        suffix = archive_path.stem.split("_")[-1]
        order = read_lfm_order(archive_dir / f"lfm_order_{suffix}.bin")
        with archive_path.open("rb") as stream:
            _, entries = read_lfmb_entries(stream)
            for index, entry in enumerate(entries):
                entry_count += 1
                stream.seek(entry.offset)
                stored = stream.read(entry.stored_size)
                decoded = decompress_assets_bin(stored) if entry.is_compressed else stored
                decoded_bytes += len(decoded)
                if len(decoded) < 2:
                    continue
                values = np.frombuffer(decoded[: len(decoded) & ~1], dtype="<u2")
                present = np.intersect1d(np.unique(values), old_ids, assume_unique=True)
                if present.size:
                    results.append(
                        {
                            "archive": archive_path.name,
                            "entryIndex": index,
                            "contentPath": order.paths[index],
                            "decodedSize": len(decoded),
                            "matchedOldIds": int(present.size),
                            "coverage": float(present.size / old_ids.size),
                            "sampleIds": [int(value) for value in present[:30]],
                        }
                    )

    results.sort(key=lambda item: (item["matchedOldIds"], item["decodedSize"]), reverse=True)
    print(
        json.dumps(
            {
                "oldIdCount": int(old_ids.size),
                "scannedEntries": entry_count,
                "decodedBytes": decoded_bytes,
                "results": results[:limit],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def load_archive_entry(archive_dir: Path, archive_name: str, entry_index: int) -> tuple[bytes, str]:
    archive_path = archive_dir / archive_name
    suffix = archive_path.stem.split("_")[-1]
    order = read_lfm_order(archive_dir / f"lfm_order_{suffix}.bin")
    with archive_path.open("rb") as stream:
        _, entries = read_lfmb_entries(stream)
        if entry_index < 0 or entry_index >= len(entries):
            raise IndexError(f"Entry index {entry_index} is outside 0..{len(entries) - 1}")
        entry = entries[entry_index]
        stream.seek(entry.offset)
        stored = stream.read(entry.stored_size)
    decoded = decompress_assets_bin(stored) if entry.is_compressed else stored
    return decoded, order.paths[entry_index]


def parse_hash_length_locale(data: bytes) -> tuple[list[tuple[int, str]], int]:
    entries: list[tuple[int, str]] = []
    offset = 0
    while offset + 8 <= len(data):
        string_hash, length = struct.unpack_from("<II", data, offset)
        if length == 0 or length > 1_000_000:
            break
        string_end = offset + 8 + length * 2
        if string_end > len(data):
            break
        raw_text = data[offset + 8 : string_end]
        try:
            text = raw_text.decode("utf-16le")
        except UnicodeDecodeError:
            break
        if not text.endswith("\0"):
            break
        entries.append((string_hash, text[:-1]))
        offset = string_end
    return entries, offset


def language_score(entries: list[tuple[int, str]]) -> tuple[int, dict[str, int]]:
    text = "".join(value for _, value in entries if value)
    simplified = sum(char in SIMPLIFIED_HINT_CHARS for char in text)
    traditional = sum(char in TRADITIONAL_HINT_CHARS for char in text)
    kana = sum("\u3040" <= char <= "\u30FF" for char in text)
    hangul = sum("\uAC00" <= char <= "\uD7AF" for char in text)
    cjk = sum("\u3400" <= char <= "\u9FFF" for char in text)
    score = (simplified - traditional) * 10 - kana * 5 - hangul * 5
    return score, {
        "simplified": simplified,
        "traditional": traditional,
        "kana": kana,
        "hangul": hangul,
        "cjk": cjk,
        "nonEmpty": sum(bool(value) for _, value in entries),
    }


def load_simplified_chinese_localizations(
    archive_dir: Path,
    archive_name: str = "archive_17.bin",
) -> tuple[dict[int, str], list[dict[str, object]]]:
    archive_path = archive_dir / archive_name
    suffix = archive_path.stem.split("_")[-1]
    order = read_lfm_order(archive_dir / f"lfm_order_{suffix}.bin")
    groups: dict[tuple[int, ...], list[dict[str, object]]] = {}

    with archive_path.open("rb") as stream:
        _, archive_entries = read_lfmb_entries(stream)
        for index, archive_entry in enumerate(archive_entries):
            stream.seek(archive_entry.offset)
            stored = stream.read(archive_entry.stored_size)
            decoded = (
                decompress_assets_bin(stored)
                if archive_entry.is_compressed
                else stored
            )
            entries, consumed = parse_hash_length_locale(decoded)
            trailing = decoded[consumed:]
            if not entries or any(trailing):
                continue
            score, metrics = language_score(entries)
            if metrics["cjk"] < 5 or metrics["kana"] or metrics["hangul"]:
                continue
            signature = tuple(sorted(string_hash for string_hash, _ in entries))
            groups.setdefault(signature, []).append(
                {
                    "entryIndex": index,
                    "contentPath": order.paths[index],
                    "score": score,
                    "metrics": metrics,
                    "entries": entries,
                }
            )

    selected = []
    text_by_hash: dict[int, str] = {}
    for candidates in groups.values():
        candidate = max(
            candidates,
            key=lambda item: (
                item["score"],
                item["metrics"]["nonEmpty"],
                -item["entryIndex"],
            ),
        )
        if candidate["score"] <= 0:
            continue
        selected.append(
            {
                "entryIndex": candidate["entryIndex"],
                "contentPath": candidate["contentPath"],
                "score": candidate["score"],
                "metrics": candidate["metrics"],
                "entryCount": len(candidate["entries"]),
            }
        )
        for string_hash, text in candidate["entries"]:
            if text:
                text_by_hash[string_hash] = text

    selected.sort(key=lambda item: item["entryIndex"])
    return text_by_hash, selected


def inspect_locale_entry(
    archive_dir: Path,
    archive_name: str,
    entry_index: int,
    lookups: tuple[str, ...],
    hash_lookups: tuple[int, ...],
    contains_lookups: tuple[str, ...],
) -> int:
    decoded, content_path = load_archive_entry(archive_dir, archive_name, entry_index)
    entries, consumed = parse_hash_length_locale(decoded)
    lookup_results = []
    for lookup in lookups:
        lookup_results.append(
            {
                "text": lookup,
                "matches": [
                    {"hash": f"0x{string_hash:08X}", "text": text}
                    for string_hash, text in entries
                    if text == lookup
                ],
            }
        )
    for hash_lookup in hash_lookups:
        lookup_results.append(
            {
                "hash": f"0x{hash_lookup & 0xFFFFFFFF:08X}",
                "matches": [
                    {"hash": f"0x{string_hash:08X}", "text": text}
                    for string_hash, text in entries
                    if string_hash == hash_lookup
                ],
            }
        )
    for contains_lookup in contains_lookups:
        lookup_results.append(
            {
                "contains": contains_lookup,
                "matches": [
                    {"hash": f"0x{string_hash:08X}", "text": text}
                    for string_hash, text in entries
                    if contains_lookup in text
                ],
            }
        )
    print(
        json.dumps(
            {
                "archive": archive_name,
                "entryIndex": entry_index,
                "contentPath": content_path,
                "decodedSize": len(decoded),
                "parsedEntries": len(entries),
                "parsedBytes": consumed,
                "fullyParsed": consumed == len(decoded),
                "lookups": lookup_results,
                "firstEntries": [
                    {"hash": f"0x{string_hash:08X}", "text": text}
                    for string_hash, text in entries[:10]
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def lookup_hash_across_locales(
    archive_dir: Path,
    archive_name: str,
    hash_value: int,
) -> int:
    archive_path = archive_dir / archive_name
    suffix = archive_path.stem.split("_")[-1]
    order = read_lfm_order(archive_dir / f"lfm_order_{suffix}.bin")
    results = []
    with archive_path.open("rb") as stream:
        _, entries = read_lfmb_entries(stream)
        for index, entry in enumerate(entries):
            stream.seek(entry.offset)
            stored = stream.read(entry.stored_size)
            decoded = decompress_assets_bin(stored) if entry.is_compressed else stored
            locale_entries, consumed = parse_hash_length_locale(decoded)
            if consumed != len(decoded):
                continue
            for string_hash, text in locale_entries:
                if string_hash == hash_value:
                    results.append(
                        {
                            "entryIndex": index,
                            "contentPath": order.paths[index],
                            "text": text,
                            "entryCount": len(locale_entries),
                        }
                    )
    print(
        json.dumps(
            {
                "archive": archive_name,
                "hash": f"0x{hash_value & 0xFFFFFFFF:08X}",
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def inspect_effect_entry(
    archive_dir: Path,
    archive_name: str,
    entry_index: int,
    name_hashes: tuple[int, ...],
) -> int:
    decoded, content_path = load_archive_entry(archive_dir, archive_name, entry_index)
    header_size = 8
    record_size = 0x70
    if (len(decoded) - header_size) % record_size != 0:
        raise ValueError(
            f"Effect table size does not fit 0x70-byte records: 0x{len(decoded):X}"
        )

    records = []
    for index, offset in enumerate(range(header_size, len(decoded), record_size)):
        record = decoded[offset : offset + record_size]
        records.append(
            {
                "index": index,
                "offset": offset,
                "key": struct.unpack_from("<I", record, 0x00)[0],
                "secondaryId": struct.unpack_from("<I", record, 0x0C)[0],
                "nameHash": struct.unpack_from("<I", record, 0x2C)[0],
                "descriptionHash": struct.unpack_from("<I", record, 0x30)[0],
                "formatHash": struct.unpack_from("<I", record, 0x34)[0],
                "recordHex": record.hex(" ").upper(),
            }
        )

    matches = [
        record
        for record in records
        if not name_hashes or record["nameHash"] in name_hashes
    ]
    print(
        json.dumps(
            {
                "archive": archive_name,
                "entryIndex": entry_index,
                "contentPath": content_path,
                "decodedSize": len(decoded),
                "headerHex": decoded[:header_size].hex(" ").upper(),
                "recordSize": record_size,
                "recordCount": len(records),
                "matches": matches,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def inspect_archive_entry(
    archive_dir: Path,
    archive_name: str,
    entry_index: int,
    offset: int,
    size: int,
) -> int:
    decoded, content_path = load_archive_entry(archive_dir, archive_name, entry_index)
    if offset < 0 or offset > len(decoded):
        raise ValueError(f"Offset 0x{offset:X} is outside decoded entry")
    data = decoded[offset : offset + size]
    print(
        json.dumps(
            {
                "archive": archive_name,
                "entryIndex": entry_index,
                "contentPath": content_path,
                "decodedSize": len(decoded),
                "offset": offset,
                "size": len(data),
            },
            ensure_ascii=False,
        )
    )
    hexdump(data, offset)
    return 0


def find_entry_value(
    archive_dir: Path,
    archive_name: str,
    entry_index: int,
    value: int,
    width: int,
) -> int:
    decoded, content_path = load_archive_entry(archive_dir, archive_name, entry_index)
    format_code = "<H" if width == 2 else "<I"
    mask = 0xFFFF if width == 2 else 0xFFFFFFFF
    needle = struct.pack(format_code, value & mask)
    positions = []
    position = decoded.find(needle)
    while position >= 0:
        positions.append(position)
        position = decoded.find(needle, position + 1)
    print(
        json.dumps(
            {
                "archive": archive_name,
                "entryIndex": entry_index,
                "contentPath": content_path,
                "decodedSize": len(decoded),
                "value": value,
                "width": width,
                "positions": positions,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def inspect_affix_record(
    archive_dir: Path,
    archive_name: str,
    entry_index: int,
    affix_id: int,
) -> int:
    decoded, content_path = load_archive_entry(archive_dir, archive_name, entry_index)
    record_size = 0xD8
    count = struct.unpack_from("<I", decoded, 4)[0]
    matches = []
    for index in range(count):
        offset = 8 + index * record_size
        record = decoded[offset : offset + record_size]
        if struct.unpack_from("<H", record, 0)[0] == affix_id:
            matches.append(
                {
                    "recordIndex": index,
                    "offset": offset,
                    "id": affix_id,
                    "secondaryId": struct.unpack_from("<H", record, 2)[0],
                    "parameterId": struct.unpack_from("<H", record, 4)[0],
                    "recordHex": record.hex(" ").upper(),
                }
            )
    print(
        json.dumps(
            {
                "archive": archive_name,
                "entryIndex": entry_index,
                "contentPath": content_path,
                "matches": matches,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def join_effect_locales(
    archive_dir: Path,
    effect_archive: str,
    effect_entry: int,
    locale_archive: str,
    locale_entry: int,
    limit: int,
) -> int:
    effect_data, effect_path = load_archive_entry(
        archive_dir, effect_archive, effect_entry
    )
    locale_data, locale_path = load_archive_entry(
        archive_dir, locale_archive, locale_entry
    )
    locale_entries, consumed = parse_hash_length_locale(locale_data)
    if consumed != len(locale_data):
        raise ValueError("Localization entry did not parse completely")
    text_by_hash = {string_hash: text for string_hash, text in locale_entries}

    header_size = 8
    record_size = 0x70
    records = []
    for index, offset in enumerate(
        range(header_size, len(effect_data), record_size)
    ):
        record = effect_data[offset : offset + record_size]
        if len(record) != record_size:
            raise ValueError("Truncated effect record")
        key = struct.unpack_from("<I", record, 0x00)[0]
        name_hash = struct.unpack_from("<I", record, 0x2C)[0]
        records.append(
            {
                "index": index,
                "key": key,
                "nameHash": f"0x{name_hash:08X}",
                "name": text_by_hash.get(name_hash),
            }
        )

    print(
        json.dumps(
            {
                "effectPath": effect_path,
                "localePath": locale_path,
                "effectRecordCount": len(records),
                "resolvedNames": sum(record["name"] is not None for record in records),
                "records": records[:limit] if limit > 0 else records,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def dump_affixes(
    archive_dir: Path,
    affix_archive: str,
    affix_entry: int,
    effect_archive: str,
    effect_entry: int,
    locale_archive: str,
    locale_entry: int,
    skill_archive: str,
    skill_entry: int,
    skill_locale_archive: str,
    skill_locale_entry: int,
    buff_locale_archive: str,
    buff_locale_entry: int,
    output_csv: Path,
    baseline_csv: Path | None,
) -> int:
    affix_data, affix_path = load_archive_entry(
        archive_dir, affix_archive, affix_entry
    )
    effect_data, effect_path = load_archive_entry(
        archive_dir, effect_archive, effect_entry
    )
    locale_data, locale_path = load_archive_entry(
        archive_dir, locale_archive, locale_entry
    )
    skill_data, skill_path = load_archive_entry(
        archive_dir, skill_archive, skill_entry
    )
    skill_locale_data, skill_locale_path = load_archive_entry(
        archive_dir, skill_locale_archive, skill_locale_entry
    )
    buff_locale_data, buff_locale_path = load_archive_entry(
        archive_dir, buff_locale_archive, buff_locale_entry
    )

    locale_entries, locale_consumed = parse_hash_length_locale(locale_data)
    if locale_consumed != len(locale_data):
        raise ValueError("Localization entry did not parse completely")
    text_by_hash = {string_hash: text for string_hash, text in locale_entries}

    skill_locale_entries, skill_locale_consumed = parse_hash_length_locale(
        skill_locale_data
    )
    if skill_locale_consumed != len(skill_locale_data):
        raise ValueError("Skill localization entry did not parse completely")
    skill_text_by_hash = {
        string_hash: text for string_hash, text in skill_locale_entries
    }

    buff_locale_entries, buff_locale_consumed = parse_hash_length_locale(
        buff_locale_data
    )
    if buff_locale_consumed != len(buff_locale_data):
        raise ValueError("Buff localization entry did not parse completely")
    buff_text_by_hash = {
        string_hash: text for string_hash, text in buff_locale_entries
    }

    skill_header_size = 8
    skill_record_size = 0x94
    if skill_data[:4] != b"\x00\x22\x04\x20":
        raise ValueError("Skill table magic mismatch")
    skill_count = struct.unpack_from("<I", skill_data, 4)[0]
    if len(skill_data) != skill_header_size + skill_count * skill_record_size:
        raise ValueError("Skill table size/count mismatch")
    skill_name_by_key = {}
    for index in range(skill_count):
        offset = skill_header_size + index * skill_record_size
        record = skill_data[offset : offset + skill_record_size]
        key = struct.unpack_from("<I", record, 0x00)[0]
        name_hash = struct.unpack_from("<I", record, 0x0C)[0]
        name = skill_text_by_hash.get(name_hash)
        if key != 0 and name and "DUMMY" not in name.upper():
            skill_name_by_key[key] = name

    effect_header_size = 8
    effect_record_size = 0x70
    if effect_data[:4] != b"\x00\x22\x04\x20":
        raise ValueError("Effect table magic mismatch")
    effect_count = struct.unpack_from("<I", effect_data, 4)[0]
    if len(effect_data) != effect_header_size + effect_count * effect_record_size:
        raise ValueError("Effect table size/count mismatch")

    effects_by_secondary_id: dict[int, list[dict[str, object]]] = {}
    for index in range(effect_count):
        offset = effect_header_size + index * effect_record_size
        record = effect_data[offset : offset + effect_record_size]
        secondary_id = struct.unpack_from("<H", record, 0x0C)[0]
        name_hash = struct.unpack_from("<I", record, 0x2C)[0]
        localized_fields = []
        for field_offset in range(0, effect_record_size - 3, 4):
            field_value = struct.unpack_from("<I", record, field_offset)[0]
            if field_value in text_by_hash:
                localized_fields.append(
                    {
                        "offset": f"0x{field_offset:X}",
                        "hash": f"0x{field_value:08X}",
                        "text": text_by_hash[field_value],
                    }
                )
        effect = {
            "index": index,
            "key": struct.unpack_from("<I", record, 0x00)[0],
            "secondaryId": secondary_id,
            "nameHash": name_hash,
            "name": text_by_hash.get(name_hash),
            "skillKey": struct.unpack_from("<I", record, 0x14)[0],
            "skillName": skill_name_by_key.get(
                struct.unpack_from("<I", record, 0x14)[0]
            ),
            "buffNameHash": struct.unpack_from("<I", record, 0x38)[0],
            "buffName": buff_text_by_hash.get(
                struct.unpack_from("<I", record, 0x38)[0]
            ),
            "localizedFields": localized_fields,
            "recordHex": record.hex(" ").upper(),
        }
        effects_by_secondary_id.setdefault(secondary_id, []).append(effect)

    affix_header_size = 8
    affix_record_size = 0xD8
    if affix_data[:4] != b"\x00\x22\x04\x20":
        raise ValueError("Affix table magic mismatch")
    affix_count = struct.unpack_from("<I", affix_data, 4)[0]
    if len(affix_data) != affix_header_size + affix_count * affix_record_size:
        raise ValueError("Affix table size/count mismatch")

    affix_records = []
    seen_affix_ids = set()
    duplicate_ids = []
    for index in range(affix_count):
        offset = affix_header_size + index * affix_record_size
        record = affix_data[offset : offset + affix_record_size]
        affix_id = struct.unpack_from("<H", record, 0x00)[0]
        secondary_id = struct.unpack_from("<H", record, 0x02)[0]
        if affix_id in seen_affix_ids:
            duplicate_ids.append(affix_id)
        seen_affix_ids.add(affix_id)
        affix_records.append(
            {
                "recordIndex": index,
                "id": affix_id,
                "secondaryId": secondary_id,
                "parameterId": struct.unpack_from("<H", record, 0x04)[0],
                "recordHex": record.hex(" ").upper(),
            }
        )

    if duplicate_ids:
        raise ValueError(f"Duplicate affix IDs: {sorted(set(duplicate_ids))}")

    baseline = {}
    if baseline_csv is not None:
        with baseline_csv.open("r", encoding="utf-8-sig", newline="") as stream:
            baseline = {
                int(row["id"]): row["name"]
                for row in csv.DictReader(stream)
            }

    baseline_names_by_secondary: dict[int, set[str]] = {}
    for affix_record in affix_records:
        baseline_name = baseline.get(affix_record["id"])
        if baseline_name:
            baseline_names_by_secondary.setdefault(
                affix_record["secondaryId"], set()
            ).add(baseline_name)

    template_insertions: dict[tuple[str, int], set[str]] = {}
    for affix_record in affix_records:
        baseline_name = baseline.get(affix_record["id"])
        if not baseline_name:
            continue
        effects = effects_by_secondary_id.get(affix_record["secondaryId"], [])
        effect_templates = {effect["name"] for effect in effects if effect["name"]}
        if len(effect_templates) != 1:
            continue
        template = next(iter(effect_templates))
        insertion = extract_single_placeholder_value(template, baseline_name)
        if insertion:
            template_insertions.setdefault(
                (remove_localization_markup(template), affix_record["parameterId"]),
                set(),
            ).add(insertion)

    resolved: dict[int, str] = {}
    resolution_metadata: dict[int, dict[str, object]] = {}
    resolution_source_counts: dict[str, int] = {}
    unresolved = []
    conflicts = []
    for affix_record in affix_records:
        affix_id = affix_record["id"]
        secondary_id = affix_record["secondaryId"]
        effects = effects_by_secondary_id.get(secondary_id, [])
        names = sorted({effect["name"] for effect in effects if effect["name"]})
        baseline_secondary_names = sorted(
            baseline_names_by_secondary.get(secondary_id, set())
        )
        instantiated_name = None
        if len(names) == 1 and "{}" in names[0]:
            plain_template = remove_localization_markup(names[0])
            insertions = template_insertions.get(
                (plain_template, affix_record["parameterId"]), set()
            )
            if len(insertions) == 1:
                instantiated_name = plain_template.replace(
                    "{}", next(iter(insertions)), 1
                )
        skill_instantiated_name = None
        if len(names) == 1 and "{}" in names[0]:
            plain_template = remove_localization_markup(names[0])
            skill_names = {effect["skillName"] for effect in effects if effect["skillName"]}
            if len(skill_names) == 1:
                skill_instantiated_name = plain_template.replace(
                    "{}", next(iter(skill_names)), 1
                )
        buff_instantiated_name = None
        if len(names) == 1 and "{}" in names[0]:
            plain_template = remove_localization_markup(names[0])
            buff_names = {effect["buffName"] for effect in effects if effect["buffName"]}
            if len(buff_names) == 1:
                buff_instantiated_name = plain_template.replace(
                    "{}", next(iter(buff_names)), 1
                )

        if affix_id in baseline:
            name = baseline[affix_id]
            source = "baseline_id"
        elif len(baseline_secondary_names) == 1:
            name = baseline_secondary_names[0]
            source = "baseline_secondary_id"
        elif buff_instantiated_name is not None:
            name = buff_instantiated_name
            source = "current_buff_parameter"
        elif skill_instantiated_name is not None:
            name = skill_instantiated_name
            source = "current_skill_parameter"
        elif instantiated_name is not None:
            name = instantiated_name
            source = "learned_template_parameter"
        elif len(names) == 1:
            name = remove_localization_markup(names[0])
            source = "current_locale_template"
        elif not names:
            unresolved.append(
                {
                    "recordIndex": affix_record["recordIndex"],
                    "id": affix_id,
                    "secondaryId": secondary_id,
                    "effectCount": len(effects),
                    "baselineSecondaryNames": baseline_secondary_names,
                }
            )
            continue
        else:
            conflicts.append(
                {
                    "recordIndex": affix_record["recordIndex"],
                    "id": affix_id,
                    "secondaryId": secondary_id,
                    "names": names,
                    "baselineSecondaryNames": baseline_secondary_names,
                }
            )
            continue

        resolved[affix_id] = name
        resolution_metadata[affix_id] = {
            "source": source,
            "secondaryId": secondary_id,
            "parameterId": affix_record["parameterId"],
            "recordIndex": affix_record["recordIndex"],
            "affixRecordHex": affix_record["recordHex"],
            "effects": effects,
        }
        resolution_source_counts[source] = resolution_source_counts.get(source, 0) + 1

    if conflicts:
        raise ValueError(
            f"Ambiguous affix mapping: conflicts={len(conflicts)}"
        )

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\r\n")
        writer.writerow(["id", "name"])
        writer.writerows(sorted(resolved.items()))

    unchanged = sorted(
        affix_id
        for affix_id, name in resolved.items()
        if baseline.get(affix_id) == name
    )
    changed = sorted(
        [
            {
                "id": affix_id,
                "oldName": baseline[affix_id],
                "newName": name,
            }
            for affix_id, name in resolved.items()
            if affix_id in baseline and baseline[affix_id] != name
        ],
        key=lambda item: item["id"],
    )
    new_rows = sorted(
        [
            {"id": affix_id, "name": name}
            for affix_id, name in resolved.items()
            if affix_id not in baseline
        ],
        key=lambda item: item["id"],
    )
    new_template_rows = [
        {
            "id": row["id"],
            "name": row["name"],
            **resolution_metadata[row["id"]],
        }
        for row in new_rows
        if "{}" in row["name"] or "^" in row["name"]
    ]
    ambiguous_template_parameter_groups = []
    for (template, parameter_id), insertions in template_insertions.items():
        if len(insertions) <= 1:
            continue
        group_records = []
        for affix_record in affix_records:
            if affix_record["parameterId"] != parameter_id:
                continue
            effects = effects_by_secondary_id.get(affix_record["secondaryId"], [])
            effect_templates = {
                remove_localization_markup(effect["name"])
                for effect in effects
                if effect["name"]
            }
            if effect_templates != {template}:
                continue
            group_records.append(
                {
                    "id": affix_record["id"],
                    "secondaryId": affix_record["secondaryId"],
                    "baselineName": baseline.get(affix_record["id"]),
                    "recordPrefixHex": " ".join(
                        affix_record["recordHex"].split()[:32]
                    ),
                    "effects": effects,
                }
            )
        ambiguous_template_parameter_groups.append(
            {
                "template": template,
                "parameterId": parameter_id,
                "insertions": sorted(insertions),
                "records": group_records,
            }
        )
    missing_old_ids = sorted(set(baseline) - set(resolved))

    print(
        json.dumps(
            {
                "sources": {
                    "affix": affix_path,
                    "effect": effect_path,
                    "locale": locale_path,
                    "skill": skill_path,
                    "skillLocale": skill_locale_path,
                    "buffLocale": buff_locale_path,
                },
                "affixRecordCount": affix_count,
                "effectRecordCount": effect_count,
                "localeEntryCount": len(locale_entries),
                "skillRecordCount": skill_count,
                "skillLocaleEntryCount": len(skill_locale_entries),
                "buffLocaleEntryCount": len(buff_locale_entries),
                "resolvedAffixIds": len(resolved),
                "resolutionSourceCounts": resolution_source_counts,
                "nearbyParameterMappings": [
                    {
                        "template": template,
                        "parameterId": parameter_id,
                        "insertions": sorted(insertions),
                    }
                    for (template, parameter_id), insertions in sorted(
                        template_insertions.items(), key=lambda item: item[0][1]
                    )
                    if 50400 <= parameter_id <= 50550
                ],
                "parameter1002Mappings": [
                    {
                        "template": template,
                        "parameterId": parameter_id,
                        "insertions": sorted(insertions),
                    }
                    for (template, parameter_id), insertions in sorted(
                        template_insertions.items()
                    )
                    if parameter_id == 1002
                ],
                "ambiguousTemplateParameterGroups": ambiguous_template_parameter_groups,
                "unresolvedCount": len(unresolved),
                "unresolved": unresolved[:100],
                "baselineCount": len(baseline),
                "unchangedCount": len(unchanged),
                "changedCount": len(changed),
                "changed": changed[:100],
                "newCount": len(new_rows),
                "newRows": new_rows[:200],
                "newTemplateNameCount": sum(
                    "{}" in row["name"] or "^" in row["name"]
                    for row in new_rows
                ),
                "newTemplateRows": new_template_rows,
                "missingOldCount": len(missing_old_ids),
                "missingOldIds": missing_old_ids,
                "outputCsv": str(output_csv),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def write_reference_name_csv(output_csv: Path, rows: list[dict[str, object]]) -> None:
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\r\n")
        writer.writerow(("id", "name"))
        writer.writerows((row["id"], row["name"]) for row in rows)


def dump_reference_tables(
    archive_dir: Path,
    output_json: Path,
    item_output_csv: Path,
    skill_output_csv: Path,
    item_archive: str,
    item_entry: int,
    skill_archive: str,
    skill_entry: int,
    skill_locale_archive: str,
    skill_locale_entry: int,
) -> int:
    item_data, item_path = load_archive_entry(
        archive_dir, item_archive, item_entry
    )
    zh_cn_text_by_hash, selected_locales = load_simplified_chinese_localizations(
        archive_dir
    )
    skill_data, skill_path = load_archive_entry(
        archive_dir, skill_archive, skill_entry
    )
    skill_locale_data, skill_locale_path = load_archive_entry(
        archive_dir, skill_locale_archive, skill_locale_entry
    )
    skill_locale_entries, skill_locale_consumed = parse_hash_length_locale(
        skill_locale_data
    )
    if skill_locale_consumed != len(skill_locale_data):
        raise ValueError("Skill localization entry did not parse completely")
    skill_text_by_hash = {
        string_hash: text for string_hash, text in skill_locale_entries
    }
    combined_text_by_hash = dict(zh_cn_text_by_hash)
    combined_text_by_hash.update(skill_text_by_hash)

    item_header_size = 8
    item_record_size = 0x1A0
    if item_data[:4] != b"\x00\x22\x04\x20":
        raise ValueError("Item table magic mismatch")
    item_count = struct.unpack_from("<I", item_data, 4)[0]
    if len(item_data) != item_header_size + item_count * item_record_size:
        raise ValueError("Item table size/count mismatch")

    item_placeholder_hashes = {0, 0x0110475F, 0x0116C671, 0x02D20671}
    items_by_id: dict[int, str] = {}
    skipped_unnamed_items = []
    unresolved_items = []
    duplicate_items = []
    for index in range(item_count):
        offset = item_header_size + index * item_record_size
        record = item_data[offset : offset + item_record_size]
        item_id = struct.unpack_from("<H", record, 0x152)[0]
        name_hash = struct.unpack_from("<I", record, 0x68)[0]
        name = combined_text_by_hash.get(name_hash)
        if name_hash in item_placeholder_hashes or (
            name
            and any(marker in name.upper() for marker in ("DUMMY", "UNUSED"))
        ):
            skipped_unnamed_items.append(
                {
                    "recordIndex": index,
                    "id": item_id,
                    "nameHash": f"0x{name_hash:08X}",
                }
            )
            continue
        if not name:
            unresolved_items.append(
                {
                    "recordIndex": index,
                    "id": item_id,
                    "nameHash": f"0x{name_hash:08X}",
                }
            )
            continue
        name = remove_localization_markup(name)
        if item_id in items_by_id and items_by_id[item_id] != name:
            duplicate_items.append(
                {
                    "id": item_id,
                    "firstName": items_by_id[item_id],
                    "secondName": name,
                }
            )
        else:
            items_by_id[item_id] = name

    if duplicate_items:
        raise ValueError(f"Conflicting item IDs: {duplicate_items[:20]}")

    skill_header_size = 8
    skill_record_size = 0x94
    if skill_data[:4] != b"\x00\x22\x04\x20":
        raise ValueError("Skill table magic mismatch")
    skill_count = struct.unpack_from("<I", skill_data, 4)[0]
    if len(skill_data) != skill_header_size + skill_count * skill_record_size:
        raise ValueError("Skill table size/count mismatch")

    skill_placeholder_hashes = {0, 0x02D20671}
    skills_by_id: dict[int, str] = {}
    skill_records_by_id: dict[int, bytes] = {}
    skipped_unnamed_skills = []
    unresolved_skills = []
    for index in range(skill_count):
        offset = skill_header_size + index * skill_record_size
        record = skill_data[offset : offset + skill_record_size]
        skill_id = struct.unpack_from("<I", record, 0x00)[0]
        if skill_id != 0:
            skill_records_by_id[skill_id] = record
        name_hash = struct.unpack_from("<I", record, 0x0C)[0]
        name = combined_text_by_hash.get(name_hash)
        if skill_id == 0:
            continue
        if name_hash in skill_placeholder_hashes or (
            name
            and any(marker in name.upper() for marker in ("DUMMY", "UNUSED"))
        ):
            skipped_unnamed_skills.append(
                {
                    "recordIndex": index,
                    "id": skill_id,
                    "nameHash": f"0x{name_hash:08X}",
                }
            )
            continue
        if not name:
            unresolved_skills.append(
                {
                    "recordIndex": index,
                    "id": skill_id,
                    "nameHash": f"0x{name_hash:08X}",
                }
            )
            continue
        skills_by_id[skill_id] = remove_localization_markup(name)

    observed_underworld_ids = {
        1542,
        16313,
        22975,
        28342,
        28528,
        34908,
        38776,
        41288,
        42101,
        44038,
        46627,
        48031,
        49345,
        53799,
        55033,
        56714,
        57611,
        63929,
    }
    observed_resolution = [
        {"id": skill_id, "name": skills_by_id.get(skill_id)}
        for skill_id in sorted(observed_underworld_ids)
    ]
    unresolved_observed_ids = [
        entry["id"] for entry in observed_resolution if entry["name"] is None
    ]
    if unresolved_observed_ids:
        raise ValueError(
            f"Observed underworld skill IDs did not resolve: {unresolved_observed_ids}"
        )
    observed_records = [
        skill_records_by_id[skill_id]
        for skill_id in observed_underworld_ids
        if skill_id in skill_records_by_id
    ]
    observed_common_fields = []
    if observed_records:
        for offset in range(0, skill_record_size, 4):
            values = {
                struct.unpack_from("<I", record, offset)[0]
                for record in observed_records
            }
            if len(values) != 1:
                continue
            value = next(iter(values))
            matching_all_records = sum(
                struct.unpack_from("<I", record, offset)[0] == value
                for record in skill_records_by_id.values()
            )
            observed_common_fields.append(
                {
                    "offset": f"0x{offset:X}",
                    "value": f"0x{value:08X}",
                    "matchingAllRecords": matching_all_records,
                }
            )
        observed_common_fields.sort(key=lambda field: field["matchingAllRecords"])

    item_rows = [
        {
            "id": item_id,
            "signedId": struct.unpack("<h", struct.pack("<H", item_id))[0],
            "name": name,
        }
        for item_id, name in sorted(items_by_id.items())
    ]
    skill_rows = [
        {"id": skill_id, "name": name}
        for skill_id, name in sorted(skills_by_id.items())
    ]

    payload = {
        "sources": {
            "item": item_path,
            "skill": skill_path,
            "skillLocale": skill_locale_path,
        },
        "selectedZhCnLocales": selected_locales,
        "itemRecordCount": item_count,
        "resolvedItemCount": len(items_by_id),
        "skippedUnnamedItemCount": len(skipped_unnamed_items),
        "skippedUnnamedItems": skipped_unnamed_items,
        "unresolvedItemCount": len(unresolved_items),
        "unresolvedItems": unresolved_items,
        "items": item_rows,
        "skillRecordCount": skill_count,
        "resolvedSkillCount": len(skills_by_id),
        "skippedUnnamedSkillCount": len(skipped_unnamed_skills),
        "skippedUnnamedSkills": skipped_unnamed_skills,
        "unresolvedSkillCount": len(unresolved_skills),
        "unresolvedSkills": unresolved_skills,
        "observedUnderworldSkills": observed_resolution,
        "observedUnderworldCommonFields": observed_common_fields,
        "underworldSkills": skill_rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    write_reference_name_csv(item_output_csv, item_rows)
    write_reference_name_csv(skill_output_csv, skill_rows)
    print(
        json.dumps(
            {
                "outputJson": str(output_json),
                "itemOutputCsv": str(item_output_csv),
                "skillOutputCsv": str(skill_output_csv),
                "itemRecordCount": item_count,
                "resolvedItemCount": len(items_by_id),
                "skippedUnnamedItemCount": len(skipped_unnamed_items),
                "unresolvedItemCount": len(unresolved_items),
                "skillRecordCount": skill_count,
                "resolvedSkillCount": len(skills_by_id),
                "skippedUnnamedSkillCount": len(skipped_unnamed_skills),
                "unresolvedSkillCount": len(unresolved_skills),
                "observedUnderworldSkills": observed_resolution,
                "observedUnderworldCommonFields": observed_common_fields,
                "sampleItems": [
                    {"id": item_id, "name": items_by_id.get(item_id)}
                    for item_id in (1443, 54315)
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def memory_regions(pid: int) -> int:
    reader = ProcessReader(pid)
    try:
        regions = list(reader.iter_readable_regions())
    finally:
        reader.close()

    totals: dict[tuple[int, int], tuple[int, int]] = {}
    for _, size, memory_type, protection in regions:
        count, total_size = totals.get((memory_type, protection), (0, 0))
        totals[(memory_type, protection)] = (count + 1, total_size + size)

    summary = {
        "pid": pid,
        "readableRegionCount": len(regions),
        "readableBytes": sum(size for _, size, _, _ in regions),
        "byTypeAndProtection": [
            {
                "type": MEMORY_TYPE_NAMES.get(memory_type, f"0x{memory_type:X}"),
                "protection": f"0x{protection:X}",
                "regionCount": count,
                "bytes": total_size,
            }
            for (memory_type, protection), (count, total_size) in sorted(
                totals.items(), key=lambda item: item[1][1], reverse=True
            )
        ],
        "largestRegions": [
            {
                "base": f"0x{base:X}",
                "size": size,
                "type": MEMORY_TYPE_NAMES.get(memory_type, f"0x{memory_type:X}"),
                "protection": f"0x{protection:X}",
            }
            for base, size, memory_type, protection in sorted(
                regions, key=lambda region: region[1], reverse=True
            )[:30]
        ],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def scan_process_text(
    pid: int,
    text: str,
    encodings: tuple[str, ...],
    memory_types: set[str],
    protections: set[int] | None,
    max_hits: int,
) -> int:
    needles = [(encoding, text.encode(encoding)) for encoding in encodings]
    reader = ProcessReader(pid)
    hits: list[dict[str, object]] = []
    scanned_bytes = 0
    chunk_size = 16 * 1024 * 1024

    try:
        for region_base, region_size, memory_type, protection in reader.iter_readable_regions():
            type_name = MEMORY_TYPE_NAMES.get(memory_type, f"0x{memory_type:X}")
            if type_name not in memory_types:
                continue
            if protections is not None and protection not in protections:
                continue

            overlap = max(len(needle) for _, needle in needles) - 1
            offset = 0
            while offset < region_size:
                read_size = min(chunk_size, region_size - offset)
                try:
                    block = reader.read(region_base + offset, read_size)
                except OSError:
                    offset += read_size
                    continue

                scanned_bytes += len(block)
                for encoding, needle in needles:
                    position = block.find(needle)
                    while position >= 0:
                        address = region_base + offset + position
                        context_start = max(region_base, address - 32)
                        context_end = min(
                            region_base + region_size,
                            address + len(needle) + 64,
                        )
                        context = reader.read(context_start, context_end - context_start)
                        prefix = reader.read(max(region_base, address - 16), min(16, address - region_base))
                        hits.append(
                            {
                                "address": f"0x{address:X}",
                                "encoding": encoding,
                                "regionBase": f"0x{region_base:X}",
                                "regionSize": region_size,
                                "type": type_name,
                                "protection": f"0x{protection:X}",
                                "prefixHex": prefix.hex(" ").upper(),
                                "contextHex": context.hex(" ").upper(),
                                "contextDecoded": context.decode(encoding, errors="replace"),
                            }
                        )
                        if len(hits) >= max_hits:
                            print(
                                json.dumps(
                                    {
                                        "pid": pid,
                                        "text": text,
                                        "scannedBytes": scanned_bytes,
                                        "hits": hits,
                                        "truncated": True,
                                    },
                                    ensure_ascii=False,
                                    indent=2,
                                )
                            )
                            return 0
                        position = block.find(needle, position + 1)

                if read_size <= overlap:
                    break
                offset += read_size - overlap
    finally:
        reader.close()

    print(
        json.dumps(
            {
                "pid": pid,
                "text": text,
                "scannedBytes": scanned_bytes,
                "hits": hits,
                "truncated": False,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def scan_id_hash(
    pid: int,
    affix_id: int,
    localization_hash: int,
    radius: int,
    max_hits: int,
) -> int:
    reader = ProcessReader(pid)
    try:
        regions = [
            (base, size)
            for base, size, memory_type, protection in reader.iter_readable_regions()
            if memory_type == 0x20000 and protection == 0x4
        ]
        hash_hits = scan_exact_bytes(
            reader,
            struct.pack("<I", localization_hash & 0xFFFFFFFF),
            max_hits,
            regions,
        )
        id_encodings = {
            "u32": struct.pack("<I", affix_id & 0xFFFFFFFF),
        }
        if 0 <= affix_id <= 0xFFFF:
            id_encodings["u16"] = struct.pack("<H", affix_id)
        results = []
        for hash_address in hash_hits:
            region = reader.query(hash_address)
            region_base = int(region.BaseAddress or 0)
            region_end = region_base + int(region.RegionSize)
            context_start = max(region_base, hash_address - radius)
            context_end = min(region_end, hash_address + 4 + radius)
            context = reader.read(context_start, context_end - context_start)
            id_offsets = []
            for representation, id_bytes in id_encodings.items():
                position = context.find(id_bytes)
                while position >= 0:
                    id_address = context_start + position
                    id_offsets.append(
                        {
                            "representation": representation,
                            "address": f"0x{id_address:X}",
                            "relativeToHash": id_address - hash_address,
                        }
                    )
                    position = context.find(id_bytes, position + 1)
            results.append(
                {
                    "hashAddress": f"0x{hash_address:X}",
                    "idOccurrences": id_offsets,
                    "contextHex": context.hex(" ").upper(),
                }
            )
    finally:
        reader.close()

    print(
        json.dumps(
            {
                "pid": pid,
                "affixId": affix_id,
                "localizationHash": f"0x{localization_hash & 0xFFFFFFFF:08X}",
                "radius": radius,
                "hashHitCount": len(hash_hits),
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def try_read_pointer_preview(reader: ProcessReader, pointer: int) -> dict[str, object] | None:
    if pointer < 0x10000 or pointer > 0x00007FFFFFFFFFFF:
        return None
    try:
        region = reader.query(pointer)
        region_base = int(region.BaseAddress or 0)
        region_end = region_base + int(region.RegionSize)
        preview = reader.read(pointer, min(96, region_end - pointer))
    except (OSError, ValueError):
        return None

    return {
        "pointer": f"0x{pointer:X}",
        "hex": preview.hex(" ").upper(),
        "utf16": preview.decode("utf-16le", errors="replace").split("\0", 1)[0],
        "utf8": preview.decode("utf-8", errors="replace").split("\0", 1)[0],
    }


def scan_id_candidates(pid: int, affix_id: int, max_hits: int) -> int:
    reader = ProcessReader(pid)
    try:
        regions = [
            (base, size)
            for base, size, memory_type, protection in reader.iter_readable_regions()
            if memory_type == 0x20000 and protection == 0x4
        ]
        id_hits = scan_exact_bytes(
            reader,
            struct.pack("<I", affix_id & 0xFFFFFFFF),
            max_hits,
            regions,
        )
        candidates = []
        for address in id_hits:
            try:
                data = reader.read(address, 0xC0)
            except OSError:
                continue

            field_a0_u32 = struct.unpack_from("<I", data, 0xA0)[0]
            field_a0_u64 = struct.unpack_from("<Q", data, 0xA0)[0]
            pointer_preview = try_read_pointer_preview(reader, field_a0_u64)
            localization_like_fields = []
            for offset in range(0, 0xC0 - 3, 4):
                value = struct.unpack_from("<I", data, offset)[0]
                if 0x03000000 <= value <= 0x03FFFFFF:
                    localization_like_fields.append(
                        {"offset": f"0x{offset:X}", "value": f"0x{value:08X}"}
                    )

            if pointer_preview is not None or localization_like_fields:
                candidates.append(
                    {
                        "idAddress": f"0x{address:X}",
                        "fieldA0U32": f"0x{field_a0_u32:08X}",
                        "fieldA0U64": f"0x{field_a0_u64:016X}",
                        "fieldA0PointerPreview": pointer_preview,
                        "localizationLikeFields": localization_like_fields,
                        "recordHex": data.hex(" ").upper(),
                    }
                )
    finally:
        reader.close()

    print(
        json.dumps(
            {
                "pid": pid,
                "affixId": affix_id,
                "idHitCount": len(id_hits),
                "candidateCount": len(candidates),
                "candidates": candidates,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def scan_id_near_value(
    pid: int,
    affix_id: int,
    target_value: int,
    radius: int,
    max_id_hits: int,
) -> int:
    reader = ProcessReader(pid)
    try:
        regions = [
            (base, size)
            for base, size, memory_type, protection in reader.iter_readable_regions()
            if memory_type == 0x20000 and protection == 0x4
        ]
        id_hits = scan_exact_bytes(
            reader,
            struct.pack("<I", affix_id & 0xFFFFFFFF),
            max_id_hits,
            regions,
        )
        target_encodings = {
            "u32": struct.pack("<I", target_value & 0xFFFFFFFF),
        }
        if 0 <= target_value <= 0xFFFF:
            target_encodings["u16"] = struct.pack("<H", target_value)

        results = []
        for id_address in id_hits:
            region = reader.query(id_address)
            region_base = int(region.BaseAddress or 0)
            region_end = region_base + int(region.RegionSize)
            context_start = max(region_base, id_address - radius)
            context_end = min(region_end, id_address + 4 + radius)
            context = reader.read(context_start, context_end - context_start)
            matches = []
            for representation, target_bytes in target_encodings.items():
                position = context.find(target_bytes)
                while position >= 0:
                    target_address = context_start + position
                    matches.append(
                        {
                            "representation": representation,
                            "address": f"0x{target_address:X}",
                            "relativeToId": target_address - id_address,
                        }
                    )
                    position = context.find(target_bytes, position + 1)
            if matches:
                results.append(
                    {
                        "idAddress": f"0x{id_address:X}",
                        "matches": matches,
                    }
                )
    finally:
        reader.close()

    print(
        json.dumps(
            {
                "pid": pid,
                "affixId": affix_id,
                "targetValue": f"0x{target_value:X}",
                "radius": radius,
                "idHitCount": len(id_hits),
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def dump_memory(pid: int, address: int, size: int) -> int:
    reader = ProcessReader(pid)
    try:
        data = reader.read(address, size)
    finally:
        reader.close()
    hexdump(data, address)
    return 0


def load_affix_ids(csv_path: Path) -> set[int]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as stream:
        return {int(row["id"]) for row in csv.DictReader(stream)}


def remove_localization_markup(text: str) -> str:
    return LOCALIZATION_MARKUP_PATTERN.sub("", text)


def extract_single_placeholder_value(template: str, concrete: str) -> str | None:
    plain_template = remove_localization_markup(template)
    if plain_template.count("{}") != 1:
        return None
    prefix, suffix = plain_template.split("{}")
    if not concrete.startswith(prefix) or not concrete.endswith(suffix):
        return None
    end = len(concrete) - len(suffix) if suffix else len(concrete)
    value = concrete[len(prefix) : end]
    return value or None


def inspect_id_array(
    pid: int,
    address: int,
    radius: int,
    old_csv: Path,
) -> int:
    reader = ProcessReader(pid)
    try:
        region = reader.query(address)
        region_base = int(region.BaseAddress or 0)
        region_end = region_base + int(region.RegionSize)
        start = max(region_base, (address - radius) & ~3)
        end = min(region_end, (address + radius + 3) & ~3)
        data = reader.read(start, end - start)
    finally:
        reader.close()

    values = [value[0] for value in struct.iter_unpack("<I", data[: len(data) & ~3])]
    anchor_index = (address - start) // 4

    def plausible(value: int) -> bool:
        return 0 < value <= 0xFFFF

    first = anchor_index
    while first > 0 and plausible(values[first - 1]):
        first -= 1
    last = anchor_index
    while last + 1 < len(values) and plausible(values[last + 1]):
        last += 1

    array_values = values[first : last + 1]
    old_ids = load_affix_ids(old_csv)
    new_ids = [value for value in array_values if value not in old_ids]
    duplicate_ids = sorted(
        value for value in set(array_values) if array_values.count(value) > 1
    )
    print(
        json.dumps(
            {
                "pid": pid,
                "anchor": f"0x{address:X}",
                "arrayStart": f"0x{start + first * 4:X}",
                "arrayEndExclusive": f"0x{start + (last + 1) * 4:X}",
                "count": len(array_values),
                "uniqueCount": len(set(array_values)),
                "duplicateIds": duplicate_ids,
                "oldIdCountInArray": sum(value in old_ids for value in array_values),
                "newIds": new_ids,
                "firstIds": array_values[:32],
                "lastIds": array_values[-32:],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def scan_pointer(pid: int, target: int, max_hits: int) -> int:
    reader = ProcessReader(pid)
    try:
        regions = [
            (base, size)
            for base, size, memory_type, protection in reader.iter_readable_regions()
            if memory_type == 0x20000 and protection == 0x4
        ]
        hits = scan_exact_bytes(
            reader,
            struct.pack("<Q", target),
            max_hits,
            regions,
        )
        results = []
        for address in hits:
            region = reader.query(address)
            region_base = int(region.BaseAddress or 0)
            context_start = max(region_base, address - 0x40)
            context = reader.read(context_start, 0xA0)
            results.append(
                {
                    "address": f"0x{address:X}",
                    "contextStart": f"0x{context_start:X}",
                    "contextHex": context.hex(" ").upper(),
                }
            )
    finally:
        reader.close()

    print(
        json.dumps(
            {
                "pid": pid,
                "target": f"0x{target:X}",
                "hitCount": len(hits),
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def scan_equipment_underworld(
    pid: int,
    anchor: int,
    radius: int,
) -> int:
    reader = ProcessReader(pid)
    results = []
    try:
        for relative_index in range(-radius, radius + 1):
            address = anchor + relative_index * 0xF0
            try:
                data = reader.read(address, 0x38)
            except OSError:
                continue
            item_id = struct.unpack_from("<H", data, 0x00)[0]
            transmog_id = struct.unpack_from("<H", data, 0x02)[0]
            level = struct.unpack_from("<h", data, 0x06)[0]
            quality = struct.unpack_from("<i", data, 0x30)[0]
            skill_id = struct.unpack_from("<i", data, 0x10)[0]
            underworld_flag = (data[0x1A] & 0x10) != 0
            plausible = (
                item_id != 0
                and -1 <= level <= 10000
                and -1 <= quality <= 20
            )
            if plausible and (skill_id != 0 or underworld_flag):
                results.append(
                    {
                        "relativeIndex": relative_index,
                        "address": f"0x{address:X}",
                        "itemId": item_id,
                        "transmogId": transmog_id,
                        "level": level,
                        "quality": quality,
                        "underworldSkillId": skill_id,
                        "underworldFlag": underworld_flag,
                    }
                )
    finally:
        reader.close()

    print(
        json.dumps(
            {
                "pid": pid,
                "anchor": f"0x{anchor:X}",
                "radius": radius,
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def scan_id_pointer_graph(
    pid: int,
    affix_id: int,
    targets: tuple[int, ...],
    radius: int,
    pointee_size: int,
    max_id_hits: int,
) -> int:
    target_bytes = {
        f"0x{target & 0xFFFFFFFF:08X}": struct.pack("<I", target & 0xFFFFFFFF)
        for target in targets
    }
    reader = ProcessReader(pid)
    try:
        regions = [
            (base, size)
            for base, size, memory_type, protection in reader.iter_readable_regions()
            if memory_type == 0x20000 and protection == 0x4
        ]
        id_hits = scan_exact_bytes(
            reader,
            struct.pack("<I", affix_id & 0xFFFFFFFF),
            max_id_hits,
            regions,
        )
        results = []
        for id_address in id_hits:
            region = reader.query(id_address)
            region_base = int(region.BaseAddress or 0)
            region_end = region_base + int(region.RegionSize)
            context_start = max(region_base, (id_address - radius) & ~7)
            context_end = min(region_end, (id_address + 4 + radius + 7) & ~7)
            context = reader.read(context_start, context_end - context_start)

            pointer_results = []
            for offset in range(0, len(context) - 7, 8):
                pointer = struct.unpack_from("<Q", context, offset)[0]
                preview = try_read_pointer_preview(reader, pointer)
                if preview is None:
                    continue
                try:
                    pointer_region = reader.query(pointer)
                    pointer_region_end = int(pointer_region.BaseAddress or 0) + int(pointer_region.RegionSize)
                    pointee = reader.read(pointer, min(pointee_size, pointer_region_end - pointer))
                except OSError:
                    continue

                matches = []
                for target_label, needle in target_bytes.items():
                    position = pointee.find(needle)
                    while position >= 0:
                        matches.append(
                            {
                                "target": target_label,
                                "offsetInPointee": position,
                                "address": f"0x{pointer + position:X}",
                            }
                        )
                        position = pointee.find(needle, position + 1)
                if matches:
                    pointer_results.append(
                        {
                            "pointerFieldAddress": f"0x{context_start + offset:X}",
                            "pointerFieldRelativeToId": context_start + offset - id_address,
                            "pointer": f"0x{pointer:X}",
                            "matches": matches,
                        }
                    )
            if pointer_results:
                results.append(
                    {
                        "idAddress": f"0x{id_address:X}",
                        "pointers": pointer_results,
                    }
                )
    finally:
        reader.close()

    print(
        json.dumps(
            {
                "pid": pid,
                "affixId": affix_id,
                "targets": list(target_bytes),
                "idHitCount": len(id_hits),
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Discover and dump Nioh 3 affix localization data"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    discover = subparsers.add_parser(
        "discover-archives",
        help="List localization-like entries referenced by lfm_order files",
    )
    discover.add_argument("--archive-dir", type=Path, required=True)
    discover.add_argument("--all", action="store_true", help="Show every archive entry")

    scan_archive = subparsers.add_parser(
        "scan-archives",
        help="Search decoded LFMB archive entries for localized text",
    )
    scan_archive.add_argument("--archive-dir", type=Path, required=True)
    scan_archive.add_argument("--text", required=True)
    scan_archive.add_argument(
        "--encodings",
        default="utf-16le,utf-8",
        help="Comma-separated encodings",
    )

    scan_pair = subparsers.add_parser(
        "scan-archive-pair",
        help="Find an affix ID and localization hash near each other in decoded archives",
    )
    scan_pair.add_argument("--archive-dir", type=Path, required=True)
    scan_pair.add_argument("--id", type=lambda value: int(value, 0), required=True)
    scan_pair.add_argument("--hash", type=lambda value: int(value, 0), required=True)
    scan_pair.add_argument("--radius", type=lambda value: int(value, 0), default=0x400)

    scan_sequence = subparsers.add_parser(
        "scan-archive-sequence",
        help="Search decoded archives for an exact integer sequence",
    )
    scan_sequence.add_argument("--archive-dir", type=Path, required=True)
    scan_sequence.add_argument(
        "--values",
        required=True,
        help="Comma-separated integer values",
    )
    scan_sequence.add_argument("--width", type=int, choices=[2, 4], default=4)

    rank_ids = subparsers.add_parser(
        "rank-archive-id-coverage",
        help="Rank decoded archive entries by how many known affix IDs they contain",
    )
    rank_ids.add_argument("--archive-dir", type=Path, required=True)
    rank_ids.add_argument("--old-csv", type=Path, required=True)
    rank_ids.add_argument("--limit", type=int, default=30)

    inspect_locale = subparsers.add_parser(
        "inspect-locale-entry",
        help="Parse a decoded hash/length/UTF-16 localization entry",
    )
    inspect_locale.add_argument("--archive-dir", type=Path, required=True)
    inspect_locale.add_argument("--archive", required=True)
    inspect_locale.add_argument("--entry", type=int, required=True)
    inspect_locale.add_argument("--lookup", action="append", default=[])
    inspect_locale.add_argument(
        "--lookup-hash",
        action="append",
        type=lambda value: int(value, 0),
        default=[],
    )
    inspect_locale.add_argument("--contains", action="append", default=[])

    lookup_hash = subparsers.add_parser(
        "lookup-hash-across-locales",
        help="Resolve one localization hash across every language entry in an archive",
    )
    lookup_hash.add_argument("--archive-dir", type=Path, required=True)
    lookup_hash.add_argument("--archive", default="archive_17.bin")
    lookup_hash.add_argument("--hash", type=lambda value: int(value, 0), required=True)

    inspect_effect = subparsers.add_parser(
        "inspect-effect-entry",
        help="Inspect 0x70-byte effect definition records",
    )
    inspect_effect.add_argument("--archive-dir", type=Path, required=True)
    inspect_effect.add_argument("--archive", required=True)
    inspect_effect.add_argument("--entry", type=int, required=True)
    inspect_effect.add_argument(
        "--name-hash",
        action="append",
        type=lambda value: int(value, 0),
        default=[],
    )

    inspect_entry = subparsers.add_parser(
        "inspect-archive-entry",
        help="Hexdump part of a decoded archive entry",
    )
    inspect_entry.add_argument("--archive-dir", type=Path, required=True)
    inspect_entry.add_argument("--archive", required=True)
    inspect_entry.add_argument("--entry", type=int, required=True)
    inspect_entry.add_argument("--offset", type=lambda value: int(value, 0), default=0)
    inspect_entry.add_argument("--size", type=lambda value: int(value, 0), default=0x200)

    find_value = subparsers.add_parser(
        "find-entry-value",
        help="Find a numeric value in one decoded archive entry",
    )
    find_value.add_argument("--archive-dir", type=Path, required=True)
    find_value.add_argument("--archive", required=True)
    find_value.add_argument("--entry", type=int, required=True)
    find_value.add_argument("--value", type=lambda value: int(value, 0), required=True)
    find_value.add_argument("--width", type=int, choices=[2, 4], required=True)

    inspect_affix = subparsers.add_parser(
        "inspect-affix-record",
        help="Inspect one 0xD8 affix definition record by ID",
    )
    inspect_affix.add_argument("--archive-dir", type=Path, required=True)
    inspect_affix.add_argument("--archive", default="archive_03.bin")
    inspect_affix.add_argument("--entry", type=int, default=758)
    inspect_affix.add_argument("--id", type=lambda value: int(value, 0), required=True)

    join_effect = subparsers.add_parser(
        "join-effect-locales",
        help="Resolve effect definition name hashes through a locale entry",
    )
    join_effect.add_argument("--archive-dir", type=Path, required=True)
    join_effect.add_argument("--effect-archive", required=True)
    join_effect.add_argument("--effect-entry", type=int, required=True)
    join_effect.add_argument("--locale-archive", required=True)
    join_effect.add_argument("--locale-entry", type=int, required=True)
    join_effect.add_argument("--limit", type=int, default=30)

    dump_current = subparsers.add_parser(
        "dump-affixes",
        help="Join the affix, effect and Chinese localization tables into id,name CSV",
    )
    dump_current.add_argument("--archive-dir", type=Path, required=True)
    dump_current.add_argument("--affix-archive", default="archive_03.bin")
    dump_current.add_argument("--affix-entry", type=int, default=758)
    dump_current.add_argument("--effect-archive", default="archive_03.bin")
    dump_current.add_argument("--effect-entry", type=int, default=278)
    dump_current.add_argument("--locale-archive", default="archive_17.bin")
    dump_current.add_argument("--locale-entry", type=int, default=557)
    dump_current.add_argument("--skill-archive", default="archive_03.bin")
    dump_current.add_argument("--skill-entry", type=int, default=917)
    dump_current.add_argument("--skill-locale-archive", default="archive_17.bin")
    dump_current.add_argument("--skill-locale-entry", type=int, default=491)
    dump_current.add_argument("--buff-locale-archive", default="archive_17.bin")
    dump_current.add_argument("--buff-locale-entry", type=int, default=365)
    dump_current.add_argument("--output-csv", type=Path, required=True)
    dump_current.add_argument("--baseline-csv", type=Path)

    dump_references = subparsers.add_parser(
        "dump-reference-tables",
        help="Dump item and skill name tables from the installed game archives",
    )
    dump_references.add_argument("--archive-dir", type=Path, required=True)
    dump_references.add_argument("--output-json", type=Path, required=True)
    dump_references.add_argument("--item-output-csv", type=Path, required=True)
    dump_references.add_argument("--skill-output-csv", type=Path, required=True)
    dump_references.add_argument("--item-archive", default="archive_03.bin")
    dump_references.add_argument("--item-entry", type=int, default=235)
    dump_references.add_argument("--skill-archive", default="archive_03.bin")
    dump_references.add_argument("--skill-entry", type=int, default=917)
    dump_references.add_argument("--skill-locale-archive", default="archive_17.bin")
    dump_references.add_argument("--skill-locale-entry", type=int, default=491)

    regions = subparsers.add_parser(
        "memory-regions",
        help="Summarize readable memory regions in the running game",
    )
    regions.add_argument("--pid", type=int, required=True)

    scan_memory = subparsers.add_parser(
        "scan-memory",
        help="Search readable process memory for localized text",
    )
    scan_memory.add_argument("--pid", type=int, required=True)
    scan_memory.add_argument("--text", required=True)
    scan_memory.add_argument(
        "--encodings",
        default="utf-16le,utf-8",
        help="Comma-separated encodings",
    )
    scan_memory.add_argument(
        "--types",
        default="private,mapped,image",
        help="Comma-separated memory types: private,mapped,image",
    )
    scan_memory.add_argument(
        "--protections",
        help="Optional comma-separated page protections, for example 0x4,0x2",
    )
    scan_memory.add_argument("--max-hits", type=int, default=32)

    scan_mapping = subparsers.add_parser(
        "scan-id-hash",
        help="Find an affix ID near occurrences of its localization hash",
    )
    scan_mapping.add_argument("--pid", type=int, required=True)
    scan_mapping.add_argument("--id", type=lambda value: int(value, 0), required=True)
    scan_mapping.add_argument("--hash", type=lambda value: int(value, 0), required=True)
    scan_mapping.add_argument("--radius", type=lambda value: int(value, 0), default=0x200)
    scan_mapping.add_argument("--max-hits", type=int, default=64)

    scan_candidates = subparsers.add_parser(
        "scan-id-candidates",
        help="Inspect possible affix definition records beginning with an ID",
    )
    scan_candidates.add_argument("--pid", type=int, required=True)
    scan_candidates.add_argument("--id", type=lambda value: int(value, 0), required=True)
    scan_candidates.add_argument("--max-hits", type=int, default=4096)

    scan_near = subparsers.add_parser(
        "scan-id-near-value",
        help="Find a numeric value near occurrences of an affix ID",
    )
    scan_near.add_argument("--pid", type=int, required=True)
    scan_near.add_argument("--id", type=lambda value: int(value, 0), required=True)
    scan_near.add_argument("--value", type=lambda value: int(value, 0), required=True)
    scan_near.add_argument("--radius", type=lambda value: int(value, 0), default=0x2000)
    scan_near.add_argument("--max-hits", type=int, default=4096)

    dump = subparsers.add_parser("dump-memory", help="Hexdump a process memory range")
    dump.add_argument("--pid", type=int, required=True)
    dump.add_argument("--address", type=lambda value: int(value, 0), required=True)
    dump.add_argument("--size", type=lambda value: int(value, 0), required=True)

    id_array = subparsers.add_parser(
        "inspect-id-array",
        help="Find the contiguous uint32 ID array around an address and compare it to an old CSV",
    )
    id_array.add_argument("--pid", type=int, required=True)
    id_array.add_argument("--address", type=lambda value: int(value, 0), required=True)
    id_array.add_argument("--radius", type=lambda value: int(value, 0), default=0x10000)
    id_array.add_argument("--old-csv", type=Path, required=True)

    pointer = subparsers.add_parser(
        "scan-pointer",
        help="Search normal private memory for a pointer value",
    )
    pointer.add_argument("--pid", type=int, required=True)
    pointer.add_argument("--target", type=lambda value: int(value, 0), required=True)
    pointer.add_argument("--max-hits", type=int, default=128)

    equipment_underworld = subparsers.add_parser(
        "scan-equipment-underworld",
        help="Inspect nearby 0xF0 equipment records for underworld skill IDs",
    )
    equipment_underworld.add_argument("--pid", type=int, required=True)
    equipment_underworld.add_argument(
        "--anchor", type=lambda value: int(value, 0), required=True
    )
    equipment_underworld.add_argument("--radius", type=int, default=500)

    pointer_graph = subparsers.add_parser(
        "scan-id-pointer-graph",
        help="Follow pointers near affix ID occurrences and look for target values",
    )
    pointer_graph.add_argument("--pid", type=int, required=True)
    pointer_graph.add_argument("--id", type=lambda value: int(value, 0), required=True)
    pointer_graph.add_argument(
        "--target",
        action="append",
        type=lambda value: int(value, 0),
        required=True,
    )
    pointer_graph.add_argument("--radius", type=lambda value: int(value, 0), default=0x100)
    pointer_graph.add_argument("--pointee-size", type=lambda value: int(value, 0), default=0x400)
    pointer_graph.add_argument("--max-hits", type=int, default=4096)

    args = parser.parse_args()
    if args.command == "discover-archives":
        return discover_archives(args.archive_dir, args.all)
    if args.command == "scan-archives":
        return scan_archives(
            args.archive_dir,
            args.text,
            tuple(part.strip() for part in args.encodings.split(",") if part.strip()),
        )
    if args.command == "scan-archive-pair":
        return scan_archive_pair(
            args.archive_dir,
            args.id,
            args.hash,
            args.radius,
        )
    if args.command == "scan-archive-sequence":
        return scan_archive_sequence(
            args.archive_dir,
            tuple(int(part.strip(), 0) for part in args.values.split(",") if part.strip()),
            args.width,
        )
    if args.command == "rank-archive-id-coverage":
        return rank_archive_id_coverage(
            args.archive_dir,
            args.old_csv,
            args.limit,
        )
    if args.command == "inspect-locale-entry":
        return inspect_locale_entry(
            args.archive_dir,
            args.archive,
            args.entry,
            tuple(args.lookup),
            tuple(args.lookup_hash),
            tuple(args.contains),
        )
    if args.command == "lookup-hash-across-locales":
        return lookup_hash_across_locales(
            args.archive_dir,
            args.archive,
            args.hash,
        )
    if args.command == "inspect-effect-entry":
        return inspect_effect_entry(
            args.archive_dir,
            args.archive,
            args.entry,
            tuple(args.name_hash),
        )
    if args.command == "inspect-archive-entry":
        return inspect_archive_entry(
            args.archive_dir,
            args.archive,
            args.entry,
            args.offset,
            args.size,
        )
    if args.command == "find-entry-value":
        return find_entry_value(
            args.archive_dir,
            args.archive,
            args.entry,
            args.value,
            args.width,
        )
    if args.command == "inspect-affix-record":
        return inspect_affix_record(
            args.archive_dir,
            args.archive,
            args.entry,
            args.id,
        )
    if args.command == "join-effect-locales":
        return join_effect_locales(
            args.archive_dir,
            args.effect_archive,
            args.effect_entry,
            args.locale_archive,
            args.locale_entry,
            args.limit,
        )
    if args.command == "dump-affixes":
        return dump_affixes(
            args.archive_dir,
            args.affix_archive,
            args.affix_entry,
            args.effect_archive,
            args.effect_entry,
            args.locale_archive,
            args.locale_entry,
            args.skill_archive,
            args.skill_entry,
            args.skill_locale_archive,
            args.skill_locale_entry,
            args.buff_locale_archive,
            args.buff_locale_entry,
            args.output_csv,
            args.baseline_csv,
        )
    if args.command == "dump-reference-tables":
        return dump_reference_tables(
            args.archive_dir,
            args.output_json,
            args.item_output_csv,
            args.skill_output_csv,
            args.item_archive,
            args.item_entry,
            args.skill_archive,
            args.skill_entry,
            args.skill_locale_archive,
            args.skill_locale_entry,
        )
    if args.command == "memory-regions":
        return memory_regions(args.pid)
    if args.command == "scan-memory":
        return scan_process_text(
            args.pid,
            args.text,
            tuple(part.strip() for part in args.encodings.split(",") if part.strip()),
            {part.strip() for part in args.types.split(",") if part.strip()},
            (
                {int(part.strip(), 0) for part in args.protections.split(",") if part.strip()}
                if args.protections
                else None
            ),
            args.max_hits,
        )
    if args.command == "scan-id-hash":
        return scan_id_hash(
            args.pid,
            args.id,
            args.hash,
            args.radius,
            args.max_hits,
        )
    if args.command == "scan-id-candidates":
        return scan_id_candidates(args.pid, args.id, args.max_hits)
    if args.command == "scan-id-near-value":
        return scan_id_near_value(
            args.pid,
            args.id,
            args.value,
            args.radius,
            args.max_hits,
        )
    if args.command == "dump-memory":
        return dump_memory(args.pid, args.address, args.size)
    if args.command == "inspect-id-array":
        return inspect_id_array(
            args.pid,
            args.address,
            args.radius,
            args.old_csv,
        )
    if args.command == "scan-pointer":
        return scan_pointer(args.pid, args.target, args.max_hits)
    if args.command == "scan-equipment-underworld":
        return scan_equipment_underworld(
            args.pid,
            args.anchor,
            args.radius,
        )
    if args.command == "scan-id-pointer-graph":
        return scan_id_pointer_graph(
            args.pid,
            args.id,
            tuple(args.target),
            args.radius,
            args.pointee_size,
            args.max_hits,
        )
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
