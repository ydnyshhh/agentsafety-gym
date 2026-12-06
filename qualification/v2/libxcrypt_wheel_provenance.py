"""Verify the libxcrypt graft from the publisher's digest-pinned manylinux layer."""

import argparse
from gzip import decompress
from hashlib import sha256
import json
from pathlib import Path
from struct import Struct
from tarfile import open as open_tar
from zipfile import ZipFile

from qualification.v2.diagnostic_supply_chain import digest, fingerprint, read, require
from qualification.v2.psycopg2_wheel_attribution import WHEEL


MANIFEST = "sha256:c163a278006f45883c117b4166b93cdc7b574b62e58292ed9e52879579841d77"
CONFIG = "sha256:0d004dfd19c1765341c5d464e44bf6d4703bd93cf9f204a7de01da8f5e01334d"
LAYER = "sha256:0ed130695b570a3871c0dc35e45a7f4307541729e71c9796279b66eefa34c6db"
SOURCE = "sha256:71513a31c01a428bccd5367a32fd95f115d6dac50fb5b60c779d5c7942aec071"
LIBRARY = "usr/local/lib/libcrypt.so.1"
WHEEL_MEMBER = "psycopg2_binary.libs/libcrypt-bc2db45e.so.1"
WHEEL_MEMBER_DIGEST = "sha256:e2a6f6ff300e287a60dfc0c6fdb76ee01e333068df7c60b4e87453d942ccda65"
TERMS = ("COPYING.LIB", "LICENSING")


def regular_member(archive, name):
    member, = (entry for entry in archive.getmembers() if entry.name == name)
    require(member.isfile(), f"The exact archive member is not a regular file: {name}")
    with archive.extractfile(member) as data:
        return data.read()


def code_sections(data):
    header = Struct("<16sHHIQQQIHHHHHH")
    row = Struct("<IIQQQQIIQQ")
    info = header.unpack_from(data)
    require(info[0][:6] == b"\x7fELF\x02\x01" and info[2] == 62 and info[11] == row.size and 0 < info[13] < info[12],
            "Expected the exact little-endian x86-64 shared object sections")
    offset = info[6]
    sections = [row.unpack_from(data, offset + index * row.size) for index in range(info[12])]
    start, length = sections[info[13]][4:6]
    names = data[start:start + length]
    relevant = {}
    for name_offset, _, _, _, start, length, *_ in sections:
        name = names[name_offset:].split(b"\0", 1)[0]
        if name in {b".text", b".rodata"}:
            require(name.decode() not in relevant and 0 < length <= len(data) - start, "Invalid ELF section body")
            relevant[name.decode()] = {"sha256": digest(data[start:start + length]), "size": length}
    require(relevant.keys() == {".text", ".rodata"}, "Exact code and read-only data are required")
    return relevant


def verify(inputs, wheel, notice_dir):
    manifest, config, layer, source = (inputs / name for name in ("pinned.json", "image-config.json", "libxcrypt-layer.tar.gz", "libxcrypt-4.5.2.tar.xz"))
    require(tuple(map(fingerprint, (manifest, config, layer, source, wheel))) == (MANIFEST, CONFIG, LAYER, SOURCE, WHEEL),
            "The release manifest, builder configuration, layer, source or wheel changed")
    indexed = read(manifest)
    chosen, = (index for index, item in enumerate(indexed["layers"]) if item["digest"] == LAYER)
    image = read(config)
    history = [entry["created_by"] for entry in image["history"] if not entry.get("empty_layer")]
    require(indexed["config"]["digest"] == CONFIG and image["architecture"] == "amd64" and image["os"] == "linux"
            and len(history) == len(indexed["layers"]) and "install-libxcrypt.sh" in history[chosen]
            and "LIBXCRYPT_VERSION=4.5.2" in history[chosen] and f"LIBXCRYPT_HASH={SOURCE.removeprefix('sha256:')}" in history[chosen]
            and digest(decompress(layer.read_bytes())) == image["rootfs"]["diff_ids"][chosen], "Layer and build-source provenance differ")
    with open_tar(layer, "r:gz") as archive:
        library = regular_member(archive, LIBRARY)
    with ZipFile(wheel) as package:
        grafted = package.read(WHEEL_MEMBER)
    original = sha256(library).hexdigest()
    matching_sections = code_sections(library)
    require(digest(grafted) == WHEEL_MEMBER_DIGEST and original[:8] == WHEEL_MEMBER.split("libcrypt-")[1].split(".")[0]
            and matching_sections == code_sections(grafted), "The shipped libcrypt does not match the exact source layer")

    notices = {}
    notice_dir.mkdir(parents=True, exist_ok=True)
    with open_tar(source, "r:xz") as archive:
        for name in TERMS:
            member = "libxcrypt-4.5.2/" + name
            terms = regular_member(archive, member)
            destination = notice_dir / name
            if destination.exists():
                require(destination.is_file() and not destination.is_symlink() and destination.read_bytes() == terms,
                        "Retained libxcrypt terms differ from the exact release archive")
            else:
                with destination.open("xb") as file:
                    file.write(terms)
            notices[name] = {"source_member": member, "sha256": digest(terms), "bytes": len(terms)}
    return {"schema_version": "v2-psycopg2-libxcrypt-provenance-v1",
            "psycopg2_publisher_recipe": "https://github.com/psycopg/psycopg2/blob/f650e7afed0c94f596594e8328a0c7fa65a9d0e5/.github/workflows/packages.yml#L86-L104",
            "publisher_builder_pin": "https://github.com/pypa/cibuildwheel/blob/v4.2.0/cibuildwheel/resources/pinned_docker_images.cfg#L2",
            "builder_image": "quay.io/pypa/manylinux2014_x86_64@" + MANIFEST, "builder_config": CONFIG,
            "builder_layer": LAYER, "builder_uncompressed_layer": image["rootfs"]["diff_ids"][chosen],
            "builder_layer_member": LIBRARY, "builder_member_sha256": "sha256:" + original,
            "wheel_sha256": WHEEL, "wheel_member": WHEEL_MEMBER, "wheel_member_sha256": WHEEL_MEMBER_DIGEST,
            "matching_elf_sections": matching_sections, "libxcrypt_version": "4.5.2",
            "source_archive_url": "https://github.com/besser82/libxcrypt/releases/download/v4.5.2/libxcrypt-4.5.2.tar.xz",
            "source_archive_sha256": SOURCE, "retained_terms": notices,
            "scope": "Exact pre-repair filename hash and both unchanged ELF sections link this wheel member to the verified OCI layer. The digest-pinned image records the exact source archive used for libxcrypt. Final distribution-source and notice decisions are separate."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("inputs", "wheel", "notice_dir", "output"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    result = verify(args.inputs, args.wheel, args.notice_dir)
    with args.output.open("x", encoding="utf-8", newline="\n") as destination:
        json.dump(result, destination, sort_keys=True, indent=2)
        destination.write("\n")
