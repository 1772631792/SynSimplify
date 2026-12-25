# -*- coding: utf-8 -*-
"""U盘摆渡模式：把两个本地文件夹直接同步，不走网络、不占端口。

做法是把 U盘目录包装成一个「本地对端」，复用 SyncRunner 的扫描、比对、计划、
进度、重试和时间戳保留逻辑。这样 U盘模式的可靠性和普通同步完全一致。
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from pathlib import Path

from config import app_dir, removable_drives
from sync import CHUNK, SyncRunner, abs_path, remove_quietly, scan_tree


def _lp(path: Path) -> Path:
    """Windows 下给长路径加 \\\\?\\ 前缀，绕开 MAX_PATH=260 限制（node_modules 常见）。"""
    if os.name != "nt":
        return path
    text = str(path)
    if text.startswith("\\\\?\\"):
        return path
    try:
        absolute = os.path.abspath(text)
    except OSError:
        return path
    if len(absolute) < 240:
        return path
    if absolute.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + absolute[2:])
    return Path("\\\\?\\" + absolute)


def _set_mtime(path: Path, mtime_ms: int) -> None:
    if not mtime_ms:
        return
    try:
        stamp = int(mtime_ms) / 1000.0
        os.utime(_lp(path), (stamp, stamp))
    except (ValueError, OSError):
        pass


def _copy_file(src: Path, dest: Path, on_progress=None) -> tuple[int, int]:
    """带 .syn_part 原子落地的本机文件复制，并保留源文件修改时间。

    临时文件名用短随机名（不拼接原文件名），避免长文件名再加后缀超过 255 字符；
    偶发占用 / U盘缓存未落盘时重试两次，降低「部分失败」。
    """
    src_lp, dest_lp = _lp(src), _lp(dest)
    st = src_lp.stat()
    mtime_ms = int(st.st_mtime * 1000)
    size = st.st_size
    dest_lp.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest_lp.with_name(f".syn_{uuid.uuid4().hex[:8]}.syn_part")
    last: Exception | None = None
    for attempt in range(3):
        sent = 0
        try:
            with open(src_lp, "rb") as fin, open(tmp, "wb") as fout:
                while True:
                    chunk = fin.read(CHUNK)
                    if not chunk:
                        break
                    fout.write(chunk)
                    sent += len(chunk)
                    if on_progress:
                        on_progress(sent, size, 0.0)
            os.replace(tmp, dest_lp)
            _set_mtime(dest_lp, mtime_ms)
            return sent, mtime_ms
        except OSError as exc:
            last = exc
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            if attempt < 2:
                time.sleep(0.2 * (attempt + 1))
                continue
            raise
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise
    raise last or RuntimeError("复制失败")


class LocalFolderClient:
    """和 PeerClient 接口一致，但所有操作都在本机文件系统中完成。"""

    def __init__(self, root: str | Path, name: str = "U盘"):
        self.root = Path(root)
        self.device_name = name
        self.device_id = "usb-local"
        _lp(self.root).mkdir(parents=True, exist_ok=True)

    def close(self) -> None:
        pass

    def info(self) -> dict:
        return {"root": str(self.root), "name": self.device_name, "id": self.device_id}

    def scan(self, include_hidden: bool = False) -> dict:
        return scan_tree(self.root, include_hidden=include_hidden)

    def mkdir(self, rel: str) -> None:
        _lp(abs_path(self.root, rel)).mkdir(parents=True, exist_ok=True)

    def delete(self, rel: str) -> None:
        remove_quietly(abs_path(self.root, rel))

    def download(self, rel: str, dest: Path, on_progress=None) -> tuple[int, int]:
        src = abs_path(self.root, rel)
        if not _lp(src).is_file():
            raise FileNotFoundError(rel)
        return _copy_file(src, Path(dest), on_progress)

    def upload(self, rel: str, src: Path, mtime_ms: int, on_progress=None) -> int:
        dest = abs_path(self.root, rel)
        sent, _ = _copy_file(Path(src), dest, on_progress)
        _set_mtime(dest, mtime_ms)
        return sent


def default_usb_dir() -> str:
    """程序放在U盘里时，默认就用U盘上的 SynSimplifyData 子目录。"""
    base = app_dir()
    sys_drive = Path.home().anchor.upper()
    if base.anchor.upper() != sys_drive:
        return str(base / "SynSimplifyData")
    drives = removable_drives()
    if drives:
        return str(Path(drives[0]) / "SynSimplifyData")
    return ""


def usb_target_dir(usb_root: str | Path, local_root: str | Path,
                   sub_name: str = "") -> Path:
    """算出U盘里与本机文件夹同名的子目录，避免文件散在 SynSimplifyData 根下。

    - 指定了 sub_name 就直接用它（只取最后一级，防止越界）；
    - 否则优先用本机文件夹名，例如本机 `D:\\A1` → `E:\\SynSimplifyData\\A1`；
    - 目标电脑上本机文件夹可能改名，此时若U盘里只有一个子目录就自动认它。
    """
    base = Path(usb_root)
    if sub_name:
        clean = Path(str(sub_name).replace("\\", "/")).name
        if clean and clean not in (".", ".."):
            return base / clean
    children = [p for p in base.iterdir() if p.is_dir()] if base.is_dir() else []
    local_name = Path(local_root).name or "SynSimplify"
    candidate = base / local_name
    if candidate.is_dir() or not children:
        return candidate
    if len(children) == 1:
        return children[0]
    return candidate


def run_usb_sync(local_root: str | Path, usb_root: str | Path, mode: str,
                 mirror_delete: bool = False, include_hidden: bool = False,
                 on_event=None, cancel: threading.Event | None = None,
                 dry_run: bool = False, sub_name: str = "") -> dict:
    """执行一次本机 ↔ U盘同步，事件格式与网络同步完全相同。"""
    target = usb_target_dir(usb_root, local_root, sub_name)
    client = LocalFolderClient(target)

    def _emit(kind: str, payload: dict) -> None:
        if kind == "phase" and "手机文件列表" in str(payload.get("text", "")):
            payload = {**payload, "text": "读取U盘文件列表…"}
        elif kind == "plan":
            ops = []
            for op in payload.get("ops", []):
                op = dict(op)
                op["why"] = str(op.get("why", "")).replace("手机", "U盘").replace("电脑", "本机")
                ops.append(op)
            payload = {**payload, "ops": ops}
        if on_event:
            on_event(kind, payload)

    runner = SyncRunner(
        client, Path(local_root), str(client.root), mode,
        mirror_delete=mirror_delete and mode != "two",
        include_hidden=include_hidden,
        on_event=_emit, cancel=cancel, dry_run=dry_run,
    )
    try:
        return runner.run()
    finally:
        client.close()


__all__ = ["LocalFolderClient", "default_usb_dir", "usb_target_dir", "run_usb_sync"]
