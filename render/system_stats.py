"""This machine's load, for the render queue's System panel: CPU and RAM without any extra package (psutil
when it's installed, else Windows' own calls or Linux's /proc), and NVIDIA GPUs through nvidia-smi, which
comes with the driver. No Qt here: the panel runs nvidia-smi in the background and hands its output to
parse_nvidia_smi."""
import ctypes
import os
import shutil

try:
    import psutil                                      # noqa: F401
except ImportError:
    psutil = None

NVIDIA_QUERY = ["--query-gpu=index,name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits"]


class CpuMeter:
    """CPU load in percent since the last call, over every core."""

    def __init__(self):
        self.last = None
        self.read()

    def _times(self):
        """(idle, total) time counters, in any unit, that only grow."""
        if os.name == "nt":
            idle, kernel, user = (ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong())
            if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                return idle.value, kernel.value + user.value          # kernel time includes idle time
            return None
        try:
            with open("/proc/stat") as f:
                v = [int(x) for x in f.readline().split()[1:]]
            return v[3] + (v[4] if len(v) > 4 else 0), sum(v)
        except (OSError, ValueError, IndexError):
            return None

    def read(self):
        if psutil:
            return psutil.cpu_percent(interval=None)
        t = self._times()
        if t is None:
            return None
        if self.last is None:
            self.last = t
            return None
        di, dt = t[0] - self.last[0], t[1] - self.last[1]
        self.last = t
        return max(0.0, min(100.0, 100.0 * (1 - di / dt))) if dt > 0 else None


def memory():
    """(used, total) RAM in bytes, or None."""
    if psutil:
        m = psutil.virtual_memory()
        return m.total - m.available, m.total
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        st = MemoryStatus()
        st.dwLength = ctypes.sizeof(MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return st.ullTotalPhys - st.ullAvailPhys, st.ullTotalPhys
        return None
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":", 1)
                info[k] = int(v.split()[0]) * 1024
        return info["MemTotal"] - info.get("MemAvailable", info.get("MemFree", 0)), info["MemTotal"]
    except (OSError, ValueError, KeyError):
        return None


def find_nvidia_smi():
    """nvidia-smi, from PATH or where NVIDIA's driver puts it on Windows."""
    hit = shutil.which("nvidia-smi")
    if hit:
        return hit
    if os.name == "nt":
        for base in (os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32"),
                     os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "NVIDIA Corporation", "NVSMI")):
            p = os.path.join(base, "nvidia-smi.exe")
            if os.path.isfile(p):
                return p
    return None


def parse_nvidia_smi(text):
    """[{index, name, load, vram_used, vram_total, temp}] from nvidia-smi's CSV (MiB, percent, °C); a value the
    card doesn't report ("[N/A]") is None."""
    def num(v):
        try:
            return float(v)
        except ValueError:
            return None
    gpus = []
    for line in text.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 6 or not parts[0].isdigit():
            continue
        gpus.append({"index": int(parts[0]), "name": parts[1], "load": num(parts[2]),
                     "vram_used": num(parts[3]), "vram_total": num(parts[4]), "temp": num(parts[5])})
    return gpus


def gib(n_bytes):
    return n_bytes / 1024 ** 3
