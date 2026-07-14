# Veltrase

> A simple Windows utility for overwriting free disk space with temporary random data.

![Platform](https://img.shields.io/badge/platform-Windows-0078D6)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB)
![Interface](https://img.shields.io/badge/interface-Tkinter-lightgrey)
![Status](https://img.shields.io/badge/status-early%20development-orange)

Veltrase is a desktop privacy utility designed to make previously deleted data more difficult to recover from the free space of a Windows drive.

The application lists available local and removable drives, allows the user to select a drive, creates temporary files containing random data, fills most of the currently available free space, and then deletes the temporary files so the space becomes available again.

Veltrase does **not** intentionally delete files that currently exist on the selected drive.

---

## Important Warning

Veltrase performs a large amount of disk writing. Back up important data before using it.

This project is a **free-space overwriter**, not a complete disk-erasure or certified data-sanitization solution.

- It overwrites filesystem space that Windows currently reports as free.
- It does not erase existing files, partitions, hidden recovery areas, filesystem metadata, or inaccessible sectors.
- It cannot guarantee that deleted data is unrecoverable.
- On SSD and NVMe drives, wear levelling, TRIM, spare blocks, overprovisioning, controller behavior, and remapped cells can prevent software from overwriting every physical location that may contain old data.
- Filling the Windows system drive can temporarily affect system stability, updates, background services, and running applications.
- Veltrase deliberately keeps a safety reserve instead of filling a drive to its final byte.

For stronger protection before selling or disposing of a computer, use the storage manufacturer's secure-erase or sanitize feature, Windows device-reset options, full-disk encryption with key destruction, or a professional data-destruction service.

Use Veltrase at your own risk.

---

## Features

- Graphical Windows interface built with Tkinter
- Automatically lists local fixed and removable drives
- Displays drive letter, volume label, filesystem, total capacity, and free space
- Excludes optical, network, RAM, unavailable, and unknown drive types
- Requires explicit confirmation before writing
- Requires an additional confirmation for the Windows system drive
- Writes temporary random-data files in chunks
- Uses multiple temporary files to avoid common single-file size limits
- Shows live progress and current free-space information
- Supports cancellation
- Automatically removes temporary filler files after completion or cancellation
- Preserves a configurable safety reserve
- Uses a dedicated marker and uniquely named working directory
- Uses only the Python standard library
- Does not require third-party Python packages

---

## How Veltrase Works

Veltrase follows this process:

1. Windows is queried for available drive letters.
2. Fixed and removable drives are shown in the interface.
3. The user selects a drive.
4. Veltrase checks the drive's current capacity and free space.
5. A safety reserve is calculated.
6. The user reviews a warning and enters an exact confirmation phrase.
7. Veltrase creates a uniquely named temporary directory on the selected drive.
8. Random data is written into temporary files.
9. Writing stops when the safety reserve is reached, the filesystem refuses additional writes, or the user cancels.
10. Veltrase deletes the temporary files and working directory.
11. The overwritten space becomes free again.

The program writes only through normal filesystem operations. It does not access raw disk devices, rewrite partition tables, format volumes, or directly address physical sectors.

---

## Safety Reserve

Veltrase intentionally leaves free space available to reduce the chance of destabilizing Windows.

Current default behavior:

| Drive type | Safety reserve |
|---|---:|
| Windows system drive | At least 2 GiB or 2% of the volume |
| Other drives | At least 256 MiB or 0.5% of the volume |

The larger value is used.

These values are safety measures, not guarantees. Other programs may consume free space while Veltrase is running.

---

## Requirements

- Windows 10 or Windows 11
- Python 3.10 or newer
- Tkinter, normally included with standard Windows Python installations
- Permission to create and delete files on the selected drive

Administrator access is not always required. It may be necessary when Windows does not permit the program to create its temporary directory on the selected drive.

---

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/YOUR-USERNAME/veltrase.git
cd veltrase
```

Replace `YOUR-USERNAME` with your GitHub username.

### 2. Check Python

```bash
python --version
```

On some systems, use:

```bash
py --version
```

### 3. Run Veltrase

```bash
python main.py
```

Or:

```bash
py main.py
```

No additional packages are required.

---

## Usage

1. Close applications that are using the target drive.
2. Back up important files.
3. Run `main.py`.
4. Select the drive whose free space you want to overwrite.
5. Review the displayed drive letter, label, capacity, free space, and safety reserve.
6. Click **Overwrite selected drive's free space**.
7. Read and accept the warning.
8. Enter the confirmation phrase shown by the application.

For example, when drive `D:` is selected:

```text
OVERWRITE D:
```

When the Windows system drive is selected, Veltrase also requires:

```text
SYSTEM DRIVE
```

9. Allow the operation to finish.
10. Veltrase will remove its temporary files automatically.

Do not disconnect an external drive, force-close Python, shut down Windows, or remove power while Veltrase is writing.

---

## Cancelling an Operation

Click **Cancel** to request cancellation.

Veltrase will:

1. Stop after the current write operation can safely finish.
2. Close the active temporary file.
3. Delete temporary filler files.
4. Restore the space used by those files.

Cancellation may not be immediate because the current filesystem write must return first.

Closing the application while an overwrite is active prompts you to cancel and clean up before exiting.

---

## Temporary Files

Veltrase creates a uniquely named working directory similar to:

```text
__free_space_wiper_1234_a1b2c3d4
```

Temporary data files are named similarly to:

```text
random_fill_000001.bin
random_fill_000002.bin
random_fill_000003.bin
```

The directory also contains a marker file:

```text
.free_space_wiper_marker
```

Veltrase normally removes all of these files automatically.

If Windows, antivirus software, another application, a power interruption, or an unexpected error prevents cleanup, the application displays the paths that could not be removed. Those files may be deleted manually after confirming that their directory name begins with the Veltrase temporary prefix.

---

## HDD and SSD Behavior

### Hard Disk Drives

Free-space overwriting is generally more meaningful on traditional magnetic hard drives because normal filesystem writes are more likely to overwrite previously used physical sectors.

Even on an HDD, Veltrase cannot guarantee coverage of:

- Remapped sectors
- Bad sectors
- Hidden areas
- Filesystem metadata
- Data outside the selected partition
- Existing files that have not been deleted
- Copies stored in backups, cloud services, restore points, or other devices

### SSD and NVMe Drives

Veltrase is not a reliable substitute for a device-level sanitize operation on flash storage.

SSD and NVMe controllers may move data internally. Normal application writes do not control the exact physical flash cells used. Old data may remain in locations that the operating system cannot directly address.

For SSD or NVMe disposal, prefer one of the following:

- Manufacturer-provided secure erase
- NVMe sanitize or format features
- BIOS or UEFI storage sanitization
- Full-device encryption followed by secure key destruction
- Physical destruction when required by policy

---

## What Veltrase Does Not Do

Veltrase does not:

- Delete your personal files automatically
- Format a drive
- Erase an entire physical disk
- Remove partitions
- Wipe Windows recovery partitions
- Clear browser, application, or cloud histories directly
- Erase backups
- Bypass filesystem permissions
- Access raw disks
- Guarantee compliance with legal, government, military, or industry sanitization standards
- Guarantee that forensic recovery is impossible

Before running Veltrase, manually delete the files you no longer want retained and empty the Recycle Bin. Remember that copies may still exist in backups, synchronization folders, cloud storage, email attachments, restore points, and other user accounts.

---

## Project Structure

```text
veltrase/
├── main.py
├── README.md
├── LICENSE
└── assets/
    └── screenshots/
```

Only `main.py` is required to run the current version.

The `LICENSE` and `assets` entries are recommended for a public GitHub repository but may not exist yet.

---

## Building a Windows Executable

Veltrase can optionally be packaged as a standalone Windows executable with a packaging tool such as PyInstaller.

Install PyInstaller:

```bash
python -m pip install pyinstaller
```

Create a single-windowed executable:

```bash
python -m PyInstaller --onefile --windowed --name Veltrase main.py
```

The generated executable will normally be placed in:

```text
dist\Veltrase.exe
```

Test the packaged executable carefully on non-critical storage before distributing it.

Do not claim that the executable provides certified or guaranteed data destruction.

---

## Development

The current application uses only Python standard-library modules:

- `ctypes` for Windows drive information
- `tkinter` for the graphical interface
- `threading` and `queue` for background work and UI communication
- `os` and `secrets` for random-data generation
- `shutil` for disk-usage information
- `pathlib` for filesystem paths

Run a syntax check with:

```bash
python -m py_compile main.py
```

Run the application with:

```bash
python main.py
```

Because this utility performs intensive disk writes, development testing should use:

- A disposable virtual disk
- A test partition
- An empty USB drive
- A non-critical external drive

Do not test early or modified versions on storage containing important data.

---

## Suggested Testing Checklist

Before publishing a release, verify that Veltrase:

- Lists fixed and removable drives correctly
- Excludes network and optical drives
- Shows accurate drive capacity and free space
- Rejects an incorrect confirmation phrase
- Requires the second system-drive confirmation
- Creates temporary files only on the selected volume
- Updates progress without freezing the interface
- Stops at the configured safety reserve
- Cancels successfully
- Removes all temporary files after completion
- Removes all temporary files after cancellation
- Reports cleanup failures clearly
- Handles permission errors gracefully
- Handles a disconnected removable drive gracefully
- Handles a filesystem-full response without crashing
- Works when launched from source
- Works when packaged as an executable

---

## Privacy

Veltrase runs locally.

The current source code does not include:

- Analytics
- Telemetry
- Advertising
- Network communication
- Cloud uploads
- User accounts
- Remote control
- Automatic update checks

Review the source code and packaged releases before trusting any disk utility.

---

## Security

Disk-writing software should be treated carefully.

If you discover a security problem, avoid publicly posting instructions that could cause data loss. Report the issue privately to the repository owner with:

- A description of the problem
- Steps to reproduce it
- The affected Windows and Python versions
- Relevant error messages
- Whether any files or drives were damaged

Never test a suspected problem on storage containing irreplaceable information.

---

## Contributing

Contributions are welcome, particularly for:

- Clearer warnings and documentation
- Better accessibility
- Safer cleanup behavior
- Improved error handling
- Automated tests for non-destructive helper functions
- Localization
- Packaging and release automation
- Code signing guidance
- User-interface improvements

Changes affecting drive selection, file creation, deletion, cleanup, or safety limits should receive careful review and testing.

Please do not submit features that:

- Silently select a drive
- Remove confirmation prompts
- Delete existing user files
- Access raw disks without a separate, carefully reviewed design
- Make unsupported claims about guaranteed data destruction

---

## Roadmap

Possible future improvements include:

- Application branding and icon
- Signed Windows releases
- Dry-run mode
- Configurable safety reserve
- Detailed operation logs
- Better cleanup recovery after interruption
- Drive model and media-type detection
- Improved accessibility
- Localization support
- Automated release builds
- Unit tests
- A clear release-verification process

Roadmap items are ideas, not commitments.

---

## Frequently Asked Questions

### Does Veltrase delete my existing files?

No. It is designed to create temporary files only in currently free filesystem space. Existing files are not intentionally modified or deleted.

### Should I delete my private files first?

Yes. Veltrase overwrites free space. A file that still exists is not free space and is not targeted.

Delete the files you no longer want, empty the Recycle Bin, and then run Veltrase.

### Can Veltrase guarantee that deleted files cannot be recovered?

No. Results depend on the storage device, filesystem, controller, operating system, backups, remapped sectors, and many other factors.

### Is Veltrase suitable for SSDs?

It can write into free logical space on an SSD, but it cannot guarantee physical flash-page overwriting. Use a device-supported sanitize or secure-erase method for stronger assurance.

### Why does Veltrase leave some free space?

Completely exhausting a volume can destabilize Windows and running applications. Veltrase retains a safety reserve to reduce this risk.

### Can I use it on an external USB drive?

Yes, when Windows identifies the device as a fixed or removable drive and grants write access.

### Does it need internet access?

No.

### Does it need administrator privileges?

Not normally, but permissions on some drives or folders may require running it as Administrator.

### Is this a replacement for resetting Windows before selling a laptop?

No. Use an appropriate Windows reset and device-level sanitization process. Veltrase may be used only as an additional free-space-overwriting step.

---

## Disclaimer

This software is provided without any guarantee that it will securely erase data, prevent forensic recovery, preserve system stability, or satisfy a particular policy, regulation, contract, or legal requirement.

The authors and contributors are not responsible for data loss, hardware wear, interrupted operations, system instability, lost productivity, cleanup failures, or any other damage resulting from use or misuse of this software.

By using Veltrase, you accept responsibility for selecting the correct drive, maintaining backups, understanding the limitations of free-space overwriting, and choosing an appropriate sanitization method for your situation.

---

## License

No license has been selected for this project yet.

Before publishing the repository for public use or accepting contributions, add a license file and update this section. Common options include MIT, Apache-2.0, GPL-3.0, or a custom license reviewed by a qualified professional.

Without a license, other people generally do not automatically receive permission to copy, modify, or redistribute the project.

---

## Author

Created by **YOUR NAME**.

- GitHub: `https://github.com/YOUR-USERNAME`
- Project: `https://github.com/YOUR-USERNAME/veltrase`

Replace the placeholders before publishing.

---

## Acknowledgements

Veltrase is built with Python and Tkinter using Windows filesystem and volume APIs.

---

<p align="center">
  <strong>Veltrase</strong><br>
  Overwrite free space carefully. Understand the limits.
</p>
