from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import re
import struct
from pathlib import Path

import pefile
from capstone import CS_ARCH_X86, CS_MODE_64, Cs


PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400

MEM_COMMIT = 0x1000
PAGE_GUARD = 0x100
PAGE_NOACCESS = 0x01
READABLE_PAGE_TYPES = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}


class MemoryBasicInformation(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", wintypes.DWORD),
        ("PartitionId", wintypes.WORD),
        ("RegionSize", ctypes.c_size_t),
        ("State", wintypes.DWORD),
        ("Protect", wintypes.DWORD),
        ("Type", wintypes.DWORD),
    ]


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.ReadProcessMemory.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
]
kernel32.ReadProcessMemory.restype = wintypes.BOOL
kernel32.VirtualQueryEx.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.POINTER(MemoryBasicInformation),
    ctypes.c_size_t,
]
kernel32.VirtualQueryEx.restype = ctypes.c_size_t


def parse_int(value: str) -> int:
    return int(value, 0)


class ProcessReader:
    def __init__(self, pid: int) -> None:
        self.handle = kernel32.OpenProcess(
            PROCESS_QUERY_INFORMATION | PROCESS_VM_READ,
            False,
            pid,
        )
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self) -> None:
        if self.handle:
            kernel32.CloseHandle(self.handle)
            self.handle = None

    def read(self, address: int, size: int) -> bytes:
        buffer = ctypes.create_string_buffer(size)
        bytes_read = ctypes.c_size_t()
        ok = kernel32.ReadProcessMemory(
            self.handle,
            ctypes.c_void_p(address),
            buffer,
            size,
            ctypes.byref(bytes_read),
        )
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())
        return buffer.raw[: bytes_read.value]

    def iter_readable_regions(self):
        address = 0x10000
        maximum_address = 0x00007FFFFFFFFFFF
        mbi = MemoryBasicInformation()

        while address < maximum_address:
            result = kernel32.VirtualQueryEx(
                self.handle,
                ctypes.c_void_p(address),
                ctypes.byref(mbi),
                ctypes.sizeof(mbi),
            )
            if result == 0:
                break

            base = int(mbi.BaseAddress or 0)
            size = int(mbi.RegionSize)
            protection = int(mbi.Protect)
            page_type = protection & 0xFF
            readable = (
                mbi.State == MEM_COMMIT
                and not (protection & PAGE_GUARD)
                and page_type != PAGE_NOACCESS
                and page_type in READABLE_PAGE_TYPES
            )
            if readable and size > 0:
                yield base, size, int(mbi.Type), protection

            next_address = base + size
            if next_address <= address:
                break
            address = next_address

    def query(self, address: int) -> MemoryBasicInformation:
        mbi = MemoryBasicInformation()
        result = kernel32.VirtualQueryEx(
            self.handle,
            ctypes.c_void_p(address),
            ctypes.byref(mbi),
            ctypes.sizeof(mbi),
        )
        if result == 0:
            raise ctypes.WinError(ctypes.get_last_error())
        return mbi


def hexdump(data: bytes, start_address: int, width: int = 16) -> None:
    for offset in range(0, len(data), width):
        chunk = data[offset : offset + width]
        hex_part = " ".join(f"{byte:02X}" for byte in chunk)
        ascii_part = "".join(chr(byte) if 32 <= byte < 127 else "." for byte in chunk)
        print(f"0x{start_address + offset:016X}  {hex_part:<47}  {ascii_part}")


def describe_equipment(memory: bytes, base_address: int) -> None:
    def i16(offset: int) -> int:
        return struct.unpack_from("<h", memory, offset)[0]

    def u16(offset: int) -> int:
        return struct.unpack_from("<H", memory, offset)[0]

    def i32(offset: int) -> int:
        return struct.unpack_from("<i", memory, offset)[0]

    print("\n[equipment-layout]")
    print(f"base=0x{base_address:X}")
    print(f"item_id={i16(0x00)} (u16={u16(0x00)})")
    print(f"transmog_id={i16(0x02)} (u16={u16(0x02)})")
    print(f"level={i16(0x06)}")
    print(f"plus_value={memory[0x0A]}")
    print(f"underworld_skill_id={i32(0x10)}")
    print(f"familiarity={i32(0x14)}")
    print(f"underworld_flag_byte=0x{memory[0x1A]:02X} bit4={(memory[0x1A] >> 4) & 1}")
    print(f"quality={i32(0x30)}")

    print("\n[affix-slots]")
    for index in range(7):
        offset = 0x38 + index * 0x18
        affix_id = i32(offset)
        level = i32(offset + 4)
        prefixes = memory[offset + 8 : offset + 12]
        tail = memory[offset + 12 : offset + 0x18]
        print(
            f"slot={index + 1} addr=0x{base_address + offset:X} "
            f"id={affix_id} id_hex=0x{affix_id & 0xFFFFFFFF:08X} "
            f"level={level} prefixes={list(prefixes)} tail={tail.hex(' ').upper()}"
        )


def describe_neighbor_records(reader: ProcessReader, base_address: int, radius: int) -> None:
    print(f"\n[neighbor-records stride=0xF0 radius={radius}]")
    for relative_index in range(-radius, radius + 1):
        address = base_address + relative_index * 0xF0
        try:
            memory = reader.read(address, 0xE0)
        except OSError as error:
            print(f"index={relative_index:+d} base=0x{address:X} read_error={error}")
            continue

        item_id = struct.unpack_from("<H", memory, 0x00)[0]
        transmog_id = struct.unpack_from("<H", memory, 0x02)[0]
        level = struct.unpack_from("<h", memory, 0x06)[0]
        quality = struct.unpack_from("<i", memory, 0x30)[0]
        affixes = []
        for slot_index in range(7):
            slot_offset = 0x38 + slot_index * 0x18
            affix_id, affix_level = struct.unpack_from("<ii", memory, slot_offset)
            affixes.append(f"{affix_id}:{affix_level}")

        marker = " <== captured" if relative_index == 0 else ""
        print(
            f"index={relative_index:+d} base=0x{address:X} item={item_id} "
            f"transmog={transmog_id} level={level} quality={quality} "
            f"affixes=[{', '.join(affixes)}]{marker}"
        )


def disassemble(reader: ProcessReader, address: int, size: int = 0x80) -> None:
    code = reader.read(address, size)
    decoder = Cs(CS_ARCH_X86, CS_MODE_64)
    print(f"\n[disassembly @ 0x{address:X}]")
    for instruction in decoder.disasm(code, address):
        raw = instruction.bytes.hex(" ").upper()
        print(
            f"0x{instruction.address:016X}  {raw:<30} "
            f"{instruction.mnemonic:<8} {instruction.op_str}"
        )


def find_runtime_function(module_path: Path, rva: int) -> tuple[int, int] | None:
    pe = pefile.PE(str(module_path), fast_load=True)
    for section in pe.sections:
        if section.Name.rstrip(b"\0") != b".pdata":
            continue

        data = section.get_data()
        for offset in range(0, len(data) - 11, 12):
            begin, end, _ = struct.unpack_from("<III", data, offset)
            if begin <= rva < end:
                return begin, end
            if begin > rva:
                return None
    return None


def disassemble_function_context(
    reader: ProcessReader,
    module_path: Path,
    module_base: int,
    candidate_rva: int,
    before_count: int = 40,
    after_count: int = 20,
) -> None:
    bounds = find_runtime_function(module_path, candidate_rva)
    if bounds is None:
        print("\n[function-context] runtime function entry not found")
        return

    begin_rva, end_rva = bounds
    begin = module_base + begin_rva
    end = module_base + end_rva
    code = reader.read(begin, end - begin)
    decoder = Cs(CS_ARCH_X86, CS_MODE_64)
    instructions = list(decoder.disasm(code, begin))
    candidate = module_base + candidate_rva
    candidate_index = next(
        (index for index, instruction in enumerate(instructions) if instruction.address == candidate),
        None,
    )

    print(
        f"\n[function-context] begin=0x{begin:X} (RVA 0x{begin_rva:X}) "
        f"end=0x{end:X} (RVA 0x{end_rva:X}) size=0x{end - begin:X}"
    )
    if candidate_index is None:
        print("candidate is not an instruction boundary in the runtime function")
        return

    first = max(0, candidate_index - before_count)
    last = min(len(instructions), candidate_index + after_count + 1)
    for index in range(first, last):
        instruction = instructions[index]
        marker = "=>" if instruction.address == candidate else "  "
        raw = instruction.bytes.hex(" ").upper()
        print(
            f"{marker} 0x{instruction.address:016X}  {raw:<30} "
            f"{instruction.mnemonic:<8} {instruction.op_str}"
        )


def compile_aob(pattern: str) -> tuple[re.Pattern[bytes], int]:
    parts = pattern.split()
    expression = b"".join(b"." if part == "??" else re.escape(bytes([int(part, 16)])) for part in parts)
    return re.compile(expression, re.DOTALL), len(parts)


def scan_range(
    reader: ProcessReader,
    start: int,
    size: int,
    pattern: str,
    chunk_size: int = 4 * 1024 * 1024,
) -> list[int]:
    regex, pattern_size = compile_aob(pattern)
    overlap = max(0, pattern_size - 1)
    hits: list[int] = []
    offset = 0

    while offset < size:
        read_size = min(chunk_size, size - offset)
        try:
            block = reader.read(start + offset, read_size)
        except OSError:
            offset += read_size
            continue

        for match in regex.finditer(block):
            hit = start + offset + match.start()
            if not hits or hit != hits[-1]:
                hits.append(hit)

        if read_size <= overlap:
            break
        offset += read_size - overlap

    return hits


def find_direct_callers(
    reader: ProcessReader,
    start: int,
    size: int,
    target: int,
    chunk_size: int = 4 * 1024 * 1024,
) -> list[int]:
    hits: list[int] = []
    overlap = 4
    offset = 0

    while offset < size:
        read_size = min(chunk_size, size - offset)
        try:
            block = reader.read(start + offset, read_size)
        except OSError:
            offset += read_size
            continue

        position = block.find(b"\xE8")
        while 0 <= position <= len(block) - 5:
            call_address = start + offset + position
            relative = struct.unpack_from("<i", block, position + 1)[0]
            if call_address + 5 + relative == target:
                if not hits or call_address != hits[-1]:
                    hits.append(call_address)
            position = block.find(b"\xE8", position + 1)

        if read_size <= overlap:
            break
        offset += read_size - overlap

    return hits


def get_text_range(module_path: Path, module_base: int) -> tuple[int, int]:
    pe = pefile.PE(str(module_path), fast_load=True)
    for section in pe.sections:
        name = section.Name.rstrip(b"\0")
        if name == b".text":
            size = max(int(section.Misc_VirtualSize), int(section.SizeOfRawData))
            return module_base + int(section.VirtualAddress), size
    raise RuntimeError(".text section not found")


def scan_exact_bytes(
    reader: ProcessReader,
    needle: bytes,
    limit: int,
    regions: list[tuple[int, int]] | None = None,
) -> list[int]:
    hits: list[int] = []
    chunk_size = 4 * 1024 * 1024
    overlap = max(0, len(needle) - 1)

    region_ranges = regions
    if region_ranges is None:
        region_ranges = [
            (region_base, region_size)
            for region_base, region_size, _, _ in reader.iter_readable_regions()
        ]

    for region_base, region_size in region_ranges:
        offset = 0
        while offset < region_size:
            read_size = min(chunk_size, region_size - offset)
            try:
                block = reader.read(region_base + offset, read_size)
            except OSError:
                offset += read_size
                continue

            position = block.find(needle)
            while position >= 0:
                hit = region_base + offset + position
                if not hits or hit != hits[-1]:
                    hits.append(hit)
                if len(hits) >= limit:
                    return hits
                position = block.find(needle, position + 1)

            if read_size <= overlap:
                break
            offset += read_size - overlap

    return hits


def scan_pointer_references(
    reader: ProcessReader,
    target: int,
    limit: int,
    regions: list[tuple[int, int]] | None = None,
) -> list[int]:
    return scan_exact_bytes(reader, struct.pack("<Q", target), limit, regions)


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Nioh3 capture candidate inspector")
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--module-base", type=parse_int, required=True)
    parser.add_argument("--module-path", type=Path, required=True)
    parser.add_argument("--rva", type=parse_int, required=True)
    parser.add_argument("--equipment-base", type=parse_int, required=True)
    parser.add_argument("--record-radius", type=int, default=0)
    parser.add_argument("--pointer-scan", choices=["current-region", "all"])
    parser.add_argument("--pointer-limit", type=int, default=64)
    parser.add_argument("--clone-scan", action="store_true")
    args = parser.parse_args()

    candidate = args.module_base + args.rva
    reader = ProcessReader(args.pid)
    try:
        print(f"pid={args.pid}")
        print(f"module_base=0x{args.module_base:X}")
        print(f"candidate_rva=0x{args.rva:X}")
        print(f"candidate_va=0x{candidate:X}")
        print(f"equipment_base=0x{args.equipment_base:X}")

        disassemble(reader, candidate)
        disassemble_function_context(
            reader,
            args.module_path,
            args.module_base,
            args.rva,
        )

        print(f"\n[equipment-memory 0x{args.equipment_base:X}..+0x100]")
        equipment_region = reader.query(args.equipment_base)
        print(
            f"[equipment-region] base=0x{int(equipment_region.BaseAddress or 0):X} "
            f"allocation_base=0x{int(equipment_region.AllocationBase or 0):X} "
            f"size=0x{int(equipment_region.RegionSize):X} "
            f"type=0x{int(equipment_region.Type):X} protect=0x{int(equipment_region.Protect):X}"
        )
        equipment = reader.read(args.equipment_base, 0x100)
        hexdump(equipment, args.equipment_base)
        describe_equipment(equipment, args.equipment_base)
        if args.record_radius > 0:
            describe_neighbor_records(reader, args.equipment_base, args.record_radius)

        if args.clone_scan:
            current_region = [
                (
                    int(equipment_region.BaseAddress or 0),
                    int(equipment_region.RegionSize),
                )
            ]
            clone_hits = scan_exact_bytes(reader, equipment[:0x98], 64, current_region)
            print(
                f"\n[record-clones exact-prefix=0x98 current-region] "
                f"count={len(clone_hits)} hits={[f'0x{hit:X}' for hit in clone_hits]}"
            )

        text_start, text_size = get_text_range(args.module_path, args.module_base)
        print(f"\n[text-section] start=0x{text_start:X} size=0x{text_size:X}")
        patterns = {
            "weapon_legacy": "48 8B D5 49 8B CA E8 ?? ?? ?? ?? 48 8B 86 ?? ?? ?? ?? 48 8D 8E ?? ?? ?? ??",
            "weapon_current": "49 8B D6 48 8B CB E8 ?? ?? ?? ?? 89 BE ?? ?? ?? ?? 48 8D 8E ?? ?? ?? ??",
            "weapon_old_overwrite": "48 8B D5 49 8B CA",
            "weapon_old_tail": "48 8B 86 ?? ?? ?? ?? 48 8D 8E ?? ?? ?? ??",
            "armor_current": "49 8D 8C 24 ?? ?? ?? ?? 48 8B D3 E8 ?? ?? ?? ?? 8A 45 6F 8A 4D 67",
            "skill_bypass_hook1": "75 43 0F B7 CF E8",
            "skill_bypass_hook2": "0F 85 ?? ?? ?? ?? 48 8B 0D ?? ?? ?? ?? BA ?? ?? ?? ?? 41 C6 85 ?? ?? ?? ?? 01 48 8B 89",
        }
        for name, pattern in patterns.items():
            hits = scan_range(reader, text_start, text_size, pattern)
            formatted = ", ".join(
                f"0x{hit:X} (RVA 0x{hit - args.module_base:X})" for hit in hits[:20]
            )
            suffix = ", ..." if len(hits) > 20 else ""
            print(f"{name}: count={len(hits)} hits=[{formatted}{suffix}]")

        function_bounds = find_runtime_function(args.module_path, args.rva)
        if function_bounds is not None:
            function_start = args.module_base + function_bounds[0]
            callers = find_direct_callers(reader, text_start, text_size, function_start)
            print(
                f"\n[direct-callers of 0x{function_start:X}] count={len(callers)} "
                f"hits={[f'0x{caller:X}' for caller in callers]}"
            )
            for caller in callers[:8]:
                disassemble_function_context(
                    reader,
                    args.module_path,
                    args.module_base,
                    caller - args.module_base,
                    before_count=18,
                    after_count=8,
                )

        if args.pointer_scan:
            print("\n[pointer-references]")
            pointer_regions = None
            if args.pointer_scan == "current-region":
                pointer_regions = [
                    (
                        int(equipment_region.BaseAddress or 0),
                        int(equipment_region.RegionSize),
                    )
                ]
            hits = scan_pointer_references(
                reader,
                args.equipment_base,
                args.pointer_limit,
                pointer_regions,
            )
            print(f"count={len(hits)} (limited to {args.pointer_limit})")
            for hit in hits:
                print(f"0x{hit:X}")
    finally:
        reader.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
