#!/usr/bin/env python3
"""
Free Space Overwriter (Windows)

This program lists local fixed/removable Windows drives, lets the user choose
one, fills most of its currently free space with random data, and then deletes
the temporary filler files.

IMPORTANT:
- It does NOT delete existing files.
- Back up anything important first.
- For safety, it deliberately leaves some free space instead of filling the
  volume to the final byte.
- Free-space overwriting is mainly useful for HDDs. On SSD/NVMe storage,
  wear-leveling, spare blocks, and TRIM mean it cannot guarantee that every
  old physical flash page was overwritten.
"""

from __future__ import annotations

import ctypes
import errno
import os
import queue
import secrets
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk


APP_TITLE = "Free Space Overwriter"
TEMP_PREFIX = "__free_space_wiper_"
MARKER_NAME = ".free_space_wiper_marker"
MARKER_TEXT = "Created by Free Space Overwriter. Safe to remove.\n"

MIB = 1024 * 1024
GIB = 1024 * MIB

# A random block is refreshed periodically while writing.
BLOCK_SIZE = 4 * MIB
RANDOM_REFRESH_BYTES = 64 * MIB

# Multiple files avoid filesystem single-file size limits.
MAX_FILE_SIZE = 1 * GIB

# Do not start another write when less than this amount is available above
# the safety reserve.
MIN_WRITE_SIZE = 4 * MIB

DRIVE_REMOVABLE = 2
DRIVE_FIXED = 3


@dataclass(frozen=True)
class DriveInfo:
    root: str
    label: str
    filesystem: str
    drive_type: str
    total: int
    free: int

    @property
    def display_name(self) -> str:
        label = self.label or "No label"
        fs = self.filesystem or "Unknown filesystem"
        return (
            f"{self.root}  {label}  |  {self.drive_type}  |  {fs}  |  "
            f"Free {format_bytes(self.free)} of {format_bytes(self.total)}"
        )


def format_bytes(value: int) -> str:
    value_float = float(max(0, value))
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if value_float < 1024.0 or unit == "PiB":
            if unit == "B":
                return f"{int(value_float)} {unit}"
            return f"{value_float:.2f} {unit}"
        value_float /= 1024.0
    return f"{value_float:.2f} PiB"


def is_windows() -> bool:
    return os.name == "nt"


def list_windows_drives() -> list[DriveInfo]:
    """Return writable-looking local fixed/removable drives."""
    if not is_windows():
        return []

    kernel32 = ctypes.windll.kernel32
    drive_mask = kernel32.GetLogicalDrives()
    drives: list[DriveInfo] = []

    for index in range(26):
        if not (drive_mask & (1 << index)):
            continue

        root = f"{chr(ord('A') + index)}:\\"
        drive_type_code = kernel32.GetDriveTypeW(ctypes.c_wchar_p(root))

        # Skip optical, network, RAM, unknown, and unavailable drives.
        if drive_type_code not in (DRIVE_FIXED, DRIVE_REMOVABLE):
            continue

        free_available = ctypes.c_ulonglong(0)
        total_bytes = ctypes.c_ulonglong(0)
        total_free = ctypes.c_ulonglong(0)

        ok = kernel32.GetDiskFreeSpaceExW(
            ctypes.c_wchar_p(root),
            ctypes.byref(free_available),
            ctypes.byref(total_bytes),
            ctypes.byref(total_free),
        )
        if not ok:
            continue

        volume_name = ctypes.create_unicode_buffer(261)
        filesystem_name = ctypes.create_unicode_buffer(261)
        serial_number = ctypes.c_ulong(0)
        max_component_length = ctypes.c_ulong(0)
        filesystem_flags = ctypes.c_ulong(0)

        volume_ok = kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(root),
            volume_name,
            len(volume_name),
            ctypes.byref(serial_number),
            ctypes.byref(max_component_length),
            ctypes.byref(filesystem_flags),
            filesystem_name,
            len(filesystem_name),
        )

        label = volume_name.value if volume_ok else ""
        filesystem = filesystem_name.value if volume_ok else ""
        drive_type = "Removable" if drive_type_code == DRIVE_REMOVABLE else "Local disk"

        drives.append(
            DriveInfo(
                root=root,
                label=label,
                filesystem=filesystem,
                drive_type=drive_type,
                total=int(total_bytes.value),
                free=int(free_available.value),
            )
        )

    return drives


def system_drive_root() -> str:
    value = os.environ.get("SystemDrive", "C:")
    return value.rstrip("\\/").upper() + "\\"


def is_system_drive(root: str) -> bool:
    return root.upper() == system_drive_root().upper()


def safety_reserve_bytes(drive: DriveInfo) -> int:
    """
    Keep enough free space to reduce the chance of destabilizing Windows.

    System drive: at least 2 GiB or 2% of volume size.
    Other drives: at least 256 MiB or 0.5% of volume size.
    """
    if is_system_drive(drive.root):
        return max(2 * GIB, int(drive.total * 0.02))
    return max(256 * MIB, int(drive.total * 0.005))


def same_windows_volume(path: Path, drive_root: str) -> bool:
    path_drive = os.path.splitdrive(str(path.resolve()))[0].upper()
    selected_drive = os.path.splitdrive(drive_root)[0].upper()
    return bool(path_drive) and path_drive == selected_drive


def create_work_directory(drive_root: str) -> Path:
    """
    Create the temporary filler directory on the selected volume.

    The volume root is attempted first. For the Windows system volume, user
    directories on the same volume are also attempted if root creation is not
    permitted.
    """
    candidates: list[Path] = [Path(drive_root)]

    for env_name in ("LOCALAPPDATA", "USERPROFILE", "TEMP"):
        env_value = os.environ.get(env_name)
        if not env_value:
            continue
        candidate = Path(env_value)
        try:
            if same_windows_volume(candidate, drive_root):
                candidates.append(candidate)
        except OSError:
            continue

    errors: list[str] = []
    unique_candidates: list[Path] = []

    for candidate in candidates:
        if candidate not in unique_candidates:
            unique_candidates.append(candidate)

    for base in unique_candidates:
        folder = base / f"{TEMP_PREFIX}{os.getpid()}_{secrets.token_hex(4)}"
        try:
            folder.mkdir(parents=False, exist_ok=False)
            marker = folder / MARKER_NAME
            marker.write_text(MARKER_TEXT, encoding="utf-8")
            return folder
        except OSError as exc:
            errors.append(f"{base}: {exc}")

    details = "\n".join(errors)
    raise PermissionError(
        "Could not create a temporary folder on the selected drive.\n"
        "Try running the program as Administrator or select another drive.\n\n"
        f"{details}"
    )


def remove_work_directory(work_dir: Path, files: list[Path]) -> list[str]:
    """Best-effort cleanup. Return paths that could not be removed."""
    failures: list[str] = []

    for file_path in reversed(files):
        try:
            file_path.unlink(missing_ok=True)
        except OSError:
            failures.append(str(file_path))

    try:
        marker = work_dir / MARKER_NAME
        marker.unlink(missing_ok=True)
    except OSError:
        failures.append(str(work_dir / MARKER_NAME))

    try:
        work_dir.rmdir()
    except OSError:
        # Fall back to rmtree only for our uniquely named, marked directory.
        try:
            marker_was_present = (work_dir / MARKER_NAME).exists()
            safe_name = work_dir.name.startswith(TEMP_PREFIX)
            if safe_name and not marker_was_present:
                shutil.rmtree(work_dir)
            else:
                failures.append(str(work_dir))
        except OSError:
            failures.append(str(work_dir))

    return failures


class FreeSpaceOverwriterApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("900x520")
        self.root.minsize(760, 450)

        self.drives: list[DriveInfo] = []
        self.worker_thread: threading.Thread | None = None
        self.cancel_event = threading.Event()
        self.running = False
        self.close_when_done = False
        self.last_ui_update = 0.0
        self.ui_queue: queue.Queue[tuple[str, object]] = queue.Queue()

        self.status_var = tk.StringVar(value="Select a drive.")
        self.detail_var = tk.StringVar(
            value=(
                "This overwrites currently free space only. It does not erase "
                "files that still exist."
            )
        )
        self.progress_var = tk.DoubleVar(value=0.0)

        self._build_ui()
        self.refresh_drives()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(100, self.process_ui_queue)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=16)
        outer.pack(fill=tk.BOTH, expand=True)

        title = ttk.Label(
            outer,
            text="Free Space Overwriter",
            font=("Segoe UI", 18, "bold"),
        )
        title.pack(anchor=tk.W)

        intro = ttk.Label(
            outer,
            text=(
                "Choose a local drive. The program writes temporary random data "
                "into its free space, keeps a safety reserve, and then removes "
                "the temporary files."
            ),
            wraplength=850,
            justify=tk.LEFT,
        )
        intro.pack(anchor=tk.W, pady=(4, 12))

        warning = ttk.Label(
            outer,
            text=(
                "Warning: Close other programs first. Do not disconnect the "
                "selected drive. This causes substantial disk writes and is not "
                "a guaranteed SSD/NVMe sanitization method."
            ),
            wraplength=850,
            justify=tk.LEFT,
        )
        warning.pack(anchor=tk.W, pady=(0, 12))

        list_frame = ttk.Frame(outer)
        list_frame.pack(fill=tk.BOTH, expand=True)

        self.drive_list = tk.Listbox(
            list_frame,
            activestyle="dotbox",
            exportselection=False,
            font=("Consolas", 10),
            height=10,
        )
        scrollbar = ttk.Scrollbar(
            list_frame,
            orient=tk.VERTICAL,
            command=self.drive_list.yview,
        )
        self.drive_list.configure(yscrollcommand=scrollbar.set)
        self.drive_list.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.drive_list.bind("<<ListboxSelect>>", self.on_drive_selected)

        controls = ttk.Frame(outer)
        controls.pack(fill=tk.X, pady=(12, 8))

        self.refresh_button = ttk.Button(
            controls,
            text="Refresh drives",
            command=self.refresh_drives,
        )
        self.refresh_button.pack(side=tk.LEFT)

        self.start_button = ttk.Button(
            controls,
            text="Overwrite selected drive's free space",
            command=self.start_overwrite,
            state=tk.DISABLED,
        )
        self.start_button.pack(side=tk.LEFT, padx=(8, 0))

        self.cancel_button = ttk.Button(
            controls,
            text="Cancel",
            command=self.cancel_overwrite,
            state=tk.DISABLED,
        )
        self.cancel_button.pack(side=tk.LEFT, padx=(8, 0))

        self.progress = ttk.Progressbar(
            outer,
            variable=self.progress_var,
            maximum=100.0,
            mode="determinate",
        )
        self.progress.pack(fill=tk.X, pady=(4, 8))

        status = ttk.Label(
            outer,
            textvariable=self.status_var,
            font=("Segoe UI", 10, "bold"),
            wraplength=850,
            justify=tk.LEFT,
        )
        status.pack(anchor=tk.W)

        details = ttk.Label(
            outer,
            textvariable=self.detail_var,
            wraplength=850,
            justify=tk.LEFT,
        )
        details.pack(anchor=tk.W, pady=(4, 0))

    def refresh_drives(self) -> None:
        if self.running:
            return

        if not is_windows():
            messagebox.showerror(
                APP_TITLE,
                "This version is designed for Windows drive letters.",
            )
            self.status_var.set("Unsupported operating system.")
            return

        self.drive_list.delete(0, tk.END)
        self.drives = list_windows_drives()

        for drive in self.drives:
            self.drive_list.insert(tk.END, drive.display_name)

        self.start_button.configure(state=tk.DISABLED)
        self.progress_var.set(0.0)

        if self.drives:
            self.status_var.set(
                f"Found {len(self.drives)} local fixed/removable drive(s)."
            )
            self.detail_var.set("Select the drive whose free space you want to overwrite.")
        else:
            self.status_var.set("No suitable local drives were found.")
            self.detail_var.set(
                "Optical and network drives are intentionally not shown."
            )

    def selected_drive(self) -> DriveInfo | None:
        selection = self.drive_list.curselection()
        if not selection:
            return None
        index = int(selection[0])
        if index < 0 or index >= len(self.drives):
            return None
        return self.drives[index]

    def on_drive_selected(self, _event: object | None = None) -> None:
        if self.running:
            return

        drive = self.selected_drive()
        if not drive:
            self.start_button.configure(state=tk.DISABLED)
            return

        reserve = safety_reserve_bytes(drive)
        self.start_button.configure(state=tk.NORMAL)
        self.status_var.set(f"Selected {drive.root}")
        self.detail_var.set(
            f"Current free space: {format_bytes(drive.free)}. "
            f"Safety reserve: approximately {format_bytes(reserve)}."
        )

    def start_overwrite(self) -> None:
        if self.running:
            return

        drive = self.selected_drive()
        if not drive:
            messagebox.showwarning(APP_TITLE, "Select a drive first.")
            return

        try:
            usage = shutil.disk_usage(drive.root)
        except OSError as exc:
            messagebox.showerror(APP_TITLE, f"Could not read the drive:\n{exc}")
            return

        current_drive = DriveInfo(
            root=drive.root,
            label=drive.label,
            filesystem=drive.filesystem,
            drive_type=drive.drive_type,
            total=usage.total,
            free=usage.free,
        )
        reserve = safety_reserve_bytes(current_drive)

        if usage.free <= reserve + MIN_WRITE_SIZE:
            messagebox.showinfo(
                APP_TITLE,
                "The drive does not have enough free space above the safety "
                "reserve to start.",
            )
            return

        message = (
            f"Selected drive: {drive.root}\n"
            f"Label: {drive.label or 'No label'}\n"
            f"Free space: {format_bytes(usage.free)}\n"
            f"Safety reserve: {format_bytes(reserve)}\n\n"
            "The program will create very large temporary files containing "
            "random data. Existing files are not intentionally changed, but "
            "software can malfunction when a volume becomes nearly full.\n\n"
            "Back up important data and close other programs before continuing."
        )

        if is_system_drive(drive.root):
            message += (
                "\n\nTHIS IS THE WINDOWS SYSTEM DRIVE. Filling its free space "
                "is riskier and the program will retain a larger reserve."
            )

        if not messagebox.askyesno(
            APP_TITLE,
            message + "\n\nContinue?",
            icon=messagebox.WARNING,
        ):
            return

        expected = f"OVERWRITE {drive.root.rstrip(chr(92))}"
        typed = simpledialog.askstring(
            APP_TITLE,
            f"Type exactly:\n\n{expected}\n\nThis confirms the selected drive.",
            parent=self.root,
        )
        if typed != expected:
            messagebox.showinfo(APP_TITLE, "Confirmation did not match. Nothing was written.")
            return

        if is_system_drive(drive.root):
            second = simpledialog.askstring(
                APP_TITLE,
                "System-drive confirmation:\n\nType SYSTEM DRIVE to continue.",
                parent=self.root,
            )
            if second != "SYSTEM DRIVE":
                messagebox.showinfo(APP_TITLE, "System-drive confirmation failed.")
                return

        self.running = True
        self.close_when_done = False
        self.cancel_event.clear()
        self.progress_var.set(0.0)
        self.start_button.configure(state=tk.DISABLED)
        self.refresh_button.configure(state=tk.DISABLED)
        self.cancel_button.configure(state=tk.NORMAL)
        self.drive_list.configure(state=tk.DISABLED)
        self.status_var.set(f"Preparing {drive.root}...")
        self.detail_var.set("Do not disconnect or power off the selected drive.")

        self.worker_thread = threading.Thread(
            target=self.overwrite_worker,
            args=(current_drive, reserve),
            daemon=False,
        )
        self.worker_thread.start()

    def cancel_overwrite(self) -> None:
        if not self.running:
            return
        self.cancel_event.set()
        self.cancel_button.configure(state=tk.DISABLED)
        self.status_var.set("Cancellation requested...")
        self.detail_var.set("Finishing the current write and cleaning up temporary files.")

    def process_ui_queue(self) -> None:
        """Apply worker-thread messages from the Tk main thread."""
        try:
            while True:
                message_type, payload = self.ui_queue.get_nowait()

                if message_type == "update":
                    status, detail, progress_percent = payload
                    self.status_var.set(status)
                    self.detail_var.set(detail)
                    if progress_percent is not None:
                        self.progress_var.set(
                            max(0.0, min(100.0, float(progress_percent)))
                        )

                elif message_type == "finish":
                    self.finish_run(**payload)

        except queue.Empty:
            pass

        try:
            self.root.after(100, self.process_ui_queue)
        except tk.TclError:
            pass

    def schedule_ui_update(
        self,
        status: str,
        detail: str,
        progress_percent: float | None = None,
    ) -> None:
        self.ui_queue.put(
            ("update", (status, detail, progress_percent))
        )

    def overwrite_worker(self, drive: DriveInfo, reserve: int) -> None:
        work_dir: Path | None = None
        created_files: list[Path] = []
        bytes_written = 0
        initial_free = 0
        target_bytes = 0
        stopped_because_full = False
        error_message: str | None = None

        try:
            usage = shutil.disk_usage(drive.root)
            initial_free = usage.free
            target_bytes = max(0, initial_free - reserve)

            work_dir = create_work_directory(drive.root)

            file_number = 0
            while not self.cancel_event.is_set():
                usage = shutil.disk_usage(drive.root)
                writable_now = usage.free - reserve

                if writable_now < MIN_WRITE_SIZE:
                    break

                requested_size = min(MAX_FILE_SIZE, writable_now)
                file_number += 1
                file_path = work_dir / f"random_fill_{file_number:06d}.bin"
                created_files.append(file_path)

                try:
                    with open(file_path, "xb", buffering=0) as output:
                        remaining = requested_size
                        random_block = os.urandom(BLOCK_SIZE)
                        bytes_since_refresh = 0

                        while remaining > 0 and not self.cancel_event.is_set():
                            chunk_size = min(BLOCK_SIZE, remaining)

                            if bytes_since_refresh >= RANDOM_REFRESH_BYTES:
                                random_block = os.urandom(BLOCK_SIZE)
                                bytes_since_refresh = 0

                            chunk = (
                                random_block
                                if chunk_size == BLOCK_SIZE
                                else random_block[:chunk_size]
                            )

                            view = memoryview(chunk)
                            while view and not self.cancel_event.is_set():
                                written = output.write(view)
                                if written is None:
                                    written = 0
                                if written <= 0:
                                    raise OSError("The drive accepted zero bytes.")
                                view = view[written:]
                                bytes_written += written
                                bytes_since_refresh += written
                                remaining -= written

                            now = time.monotonic()
                            if now - self.last_ui_update >= 0.25:
                                self.last_ui_update = now
                                percent = (
                                    (bytes_written / target_bytes) * 100.0
                                    if target_bytes > 0
                                    else 100.0
                                )
                                current_free = shutil.disk_usage(drive.root).free
                                self.schedule_ui_update(
                                    f"Writing random data to {drive.root}",
                                    (
                                        f"Written {format_bytes(bytes_written)}. "
                                        f"Current free space: {format_bytes(current_free)}. "
                                        f"Temporary file {file_number}."
                                    ),
                                    percent,
                                )

                        try:
                            output.flush()
                            os.fsync(output.fileno())
                        except OSError:
                            # Some removable/filesystem combinations may not
                            # support fsync cleanly. The written data still
                            # occupies allocated filesystem blocks.
                            pass

                except OSError as exc:
                    if exc.errno in (
                        errno.ENOSPC,
                        errno.EDQUOT,
                        errno.EFBIG,
                    ):
                        stopped_because_full = True
                        break
                    raise

            if not self.cancel_event.is_set():
                self.schedule_ui_update(
                    f"Write phase completed on {drive.root}",
                    "Cleaning up temporary filler files...",
                    100.0,
                )
            else:
                self.schedule_ui_update(
                    "Write cancelled",
                    "Cleaning up temporary filler files...",
                    None,
                )

        except Exception as exc:
            error_message = f"{type(exc).__name__}: {exc}"
            self.schedule_ui_update(
                "An error occurred",
                "Cleaning up any temporary files that were created...",
                None,
            )

        cleanup_failures: list[str] = []
        if work_dir is not None:
            cleanup_failures = remove_work_directory(work_dir, created_files)

        self.ui_queue.put(
            (
                "finish",
                {
                    "drive": drive,
                    "bytes_written": bytes_written,
                    "cancelled": self.cancel_event.is_set(),
                    "stopped_because_full": stopped_because_full,
                    "error_message": error_message,
                    "cleanup_failures": cleanup_failures,
                },
            )
        )

    def finish_run(
        self,
        drive: DriveInfo,
        bytes_written: int,
        cancelled: bool,
        stopped_because_full: bool,
        error_message: str | None,
        cleanup_failures: list[str],
    ) -> None:
        self.running = False
        self.cancel_button.configure(state=tk.DISABLED)
        self.refresh_button.configure(state=tk.NORMAL)
        self.drive_list.configure(state=tk.NORMAL)
        self.start_button.configure(
            state=tk.NORMAL if self.selected_drive() else tk.DISABLED
        )

        cleanup_note = ""
        if cleanup_failures:
            unique_failures = list(dict.fromkeys(cleanup_failures))
            shown = "\n".join(unique_failures[:8])
            cleanup_note = (
                "\n\nSome temporary paths could not be removed. Delete them "
                "manually to restore free space:\n" + shown
            )

        if error_message:
            self.status_var.set("Stopped because of an error.")
            self.detail_var.set(
                f"Random data written before the error: {format_bytes(bytes_written)}."
            )
            messagebox.showerror(
                APP_TITLE,
                f"The operation stopped:\n\n{error_message}{cleanup_note}",
            )
        elif cancelled:
            self.status_var.set("Cancelled and cleaned up.")
            self.detail_var.set(
                f"Random data written before cancellation: {format_bytes(bytes_written)}."
            )
            messagebox.showinfo(
                APP_TITLE,
                "The operation was cancelled. Temporary filler files were "
                f"removed.\n\nData written: {format_bytes(bytes_written)}"
                f"{cleanup_note}",
            )
        else:
            reason = (
                "The filesystem reported that no more data could be written."
                if stopped_because_full
                else "The configured safety reserve was reached."
            )
            self.status_var.set("Free-space overwrite completed.")
            self.detail_var.set(
                f"Wrote {format_bytes(bytes_written)} and removed the temporary files."
            )
            messagebox.showinfo(
                APP_TITLE,
                "Completed.\n\n"
                f"Drive: {drive.root}\n"
                f"Random data written: {format_bytes(bytes_written)}\n"
                f"{reason}\n\n"
                "The temporary filler files were then deleted, so the free "
                "space is available again."
                f"{cleanup_note}",
            )

        self.refresh_drives()

        if self.close_when_done:
            self.root.destroy()

    def on_close(self) -> None:
        if not self.running:
            self.root.destroy()
            return

        should_cancel = messagebox.askyesno(
            APP_TITLE,
            "An overwrite is running. Cancel it, clean up temporary files, "
            "and close the program?",
            icon=messagebox.WARNING,
        )
        if should_cancel:
            self.close_when_done = True
            self.cancel_overwrite()


def main() -> None:
    root = tk.Tk()
    try:
        ttk.Style(root).theme_use("vista")
    except tk.TclError:
        pass

    FreeSpaceOverwriterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
