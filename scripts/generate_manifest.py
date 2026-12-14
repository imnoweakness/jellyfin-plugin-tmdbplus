#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

DEFAULT_MANIFEST_URL = (
    "https://github.com/cxfksword/jellyfin-plugin-tmdbplus/releases/download/manifest/manifest.json"
)
DEFAULT_CN_DOMAIN = "https://ghfast.top"
DEFAULT_TARGET_ABI = "12.0.0.0"


def generate_manifest():
    return [{
        "guid": "2792BCF5-FF66-4CA2-A7F3-00B84563F69E",
        "name": "TMDbPlus",
        "description": "jellyfin电影元数据插件，使用TheMovieDb（TMDB）获取电影与剧集元数据。",
        "overview": "jellyfin电影元数据插件",
        "owner": "cxfksword",
        "category": "Metadata",
        "imageUrl": "https://github.com/cxfksword/jellyfin-plugin-tmdbplus/raw/main/doc/logo.jpeg",
        "versions": [],
    }]


def md5sum(filepath, chunk_size=8192):
    digest = hashlib.md5()
    with open(filepath, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def get_changelog(tag, version):
    res = subprocess.run(
        ["git", "tag", "-l", "--format=%(contents)", tag],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    changelog = res.stdout.strip()
    if changelog:
        return changelog

    # 若为轻量标签或无附注内容，尝试读取该 tag 对应提交信息
    commit_res = subprocess.run(
        ["git", "log", "-1", "--pretty=%B", tag],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    commit_msg = commit_res.stdout.strip()
    return commit_msg or f"Release v{version}"


def load_existing_manifest(url, retries=3, timeout=15):
    for attempt in range(1, retries + 1):
        try:
            with urlopen(url, timeout=timeout) as resp:
                data = json.load(resp)
                print(f"[INFO] 已从远程加载现有 manifest: {url}")
                return data
        except HTTPError as err:
            if err.code == 404:
                print("[INFO] 远程未找到旧 manifest (404)，初始化新 manifest。")
                return generate_manifest()
            if attempt == retries:
                raise
            print(f"[WARN] 拉取 manifest HTTP {err.code}，第 {attempt}/{retries} 次重试...")
            time.sleep(2 * attempt)
        except URLError as err:
            if attempt == retries:
                raise RuntimeError(f"无法拉取旧 manifest ({url}): {err}") from err
            print(f"[WARN] 拉取 manifest 网络异常 ({err.reason})，第 {attempt}/{retries} 次重试...")
            time.sleep(2 * attempt)


def apply_cn_mirror(obj, cn_domain):
    prefix = "https://github.com/"
    if isinstance(obj, list):
        return [apply_cn_mirror(item, cn_domain) for item in obj]
    if isinstance(obj, dict):
        return {k: apply_cn_mirror(v, cn_domain) for k, v in obj.items()}
    if isinstance(obj, str) and obj.startswith(prefix):
        return f"{cn_domain}/{obj}"
    return obj


def write_json(path, payload):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.write("\n")


def main():
    parser = argparse.ArgumentParser(description="生成 Jellyfin 插件 manifest.json 与 manifest_cn.json")
    parser.add_argument("filename", help="插件 zip 包文件名或路径")
    parser.add_argument("tag", help="Git Tag，例如 v1.0.0")
    args = parser.parse_args()

    version = args.tag[1:] if args.tag.lower().startswith("v") else args.tag
    if not version:
        raise ValueError(f"无效的 tag: {args.tag}")

    filepath = args.filename if os.path.isabs(args.filename) else os.path.join(os.getcwd(), args.filename)
    if not os.path.isfile(filepath):
        raise FileNotFoundError(f"找不到插件包文件: {filepath}")

    target_abi = (os.environ.get("TARGET_ABI") or DEFAULT_TARGET_ABI).strip()
    manifest_url = (os.environ.get("MANIFEST_URL") or DEFAULT_MANIFEST_URL).strip()
    cn_domain = (os.environ.get("CN_DOMAIN") or DEFAULT_CN_DOMAIN).strip().rstrip("/")

    changelog = get_changelog(args.tag, version)
    checksum = md5sum(filepath)
    manifest = load_existing_manifest(manifest_url)

    if not isinstance(manifest, list) or not manifest or not isinstance(manifest[0], dict):
        raise ValueError("现有 manifest 结构异常，期望为非空 JSON 数组")

    new_version = {
        "version": version,
        "changelog": changelog,
        "targetAbi": target_abi,
        "sourceUrl": (
            f"https://github.com/cxfksword/jellyfin-plugin-tmdbplus/releases/download/"
            f"v{version}/tmdbplus_{version}.zip"
        ),
        "checksum": checksum,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
    }

    existing_versions = manifest[0].get("versions") or []
    updated_versions = [v for v in existing_versions if v.get("version") != version]
    updated_versions.insert(0, new_version)
    manifest[0]["versions"] = updated_versions

    write_json("manifest.json", manifest)
    manifest_cn = apply_cn_mirror(manifest, cn_domain)
    write_json("manifest_cn.json", manifest_cn)

    print(f"[INFO] 版本 {version} 已写入 manifest.json 与 manifest_cn.json，MD5: {checksum}")


if __name__ == "__main__":
    main()
