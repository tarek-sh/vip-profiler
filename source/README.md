# Source code of VIP Profiler

This folder is for programmers. Do you only want to use the program?
**[Download the portable program](https://github.com/tarek-sh/vip-profiler/releases/latest)**

| Folder or file | What it is |
|---|---|
| `vipprofiler/` | the program |
| `examples/` | example code for Arduino |
| `run.bat` | start the program with Python (needs Python 3.10 or newer, and internet once) |
| `build_exe.bat` | build the portable .exe (needs Python 3.12, and internet once). The result is in `dist` |
| `packaging/` | recipe and exact package versions for the .exe |
| `tests/` | automatic tests |
| `website/` | style files of the landing page. The page itself is in [`docs`](../docs) |

## Tests

`tests/run_all.sh` runs all automatic tests (storage, drawing stability, acquisition, reliability, speed,
automatic start, and the full window with a simulated board). They need Linux because they use pseudo serial
ports. `test_store`, `test_render`, `gui_run`, `gui_long`, `gui_full` and `gui_v14` also run on Windows.
