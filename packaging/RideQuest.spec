# Build with:  scripts/build-app.sh   (or: pyinstaller packaging/RideQuest.spec)
from PyInstaller.utils.hooks import collect_submodules

ROOT = "../"
a = Analysis(
    [ROOT + "packaging/launch.py"],
    pathex=[ROOT],
    datas=[
        (ROOT + "ridequest/web", "ridequest/web"),
        (ROOT + "ridequest/data", "ridequest/data"),
        (ROOT + "wow-addon/RideQuest", "wow-addon/RideQuest"),  # wowtrack.ADDON_SRC
    ],
    hiddenimports=collect_submodules("bleak") + collect_submodules("pynput") + ["ridequest.menubar"],
    excludes=["tkinter", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Ride Quest",
          console=False, argv_emulation=False, target_arch=None)
coll = COLLECT(exe, a.binaries, a.datas, name="Ride Quest")
app = BUNDLE(
    coll,
    name="Ride Quest.app",
    icon=ROOT + "packaging/RideQuest.icns",
    bundle_identifier="io.github.datadoktergroen.ridequest",
    info_plist={
        "CFBundleDisplayName": "Ride Quest",
        "CFBundleShortVersionString": "0.1.0",
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
        "NSBluetoothAlwaysUsageDescription":
            "Ride Quest reads your trainer's power and your Zwift controller's buttons over Bluetooth.",
        # The window shows the app's own page on http://127.0.0.1.
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
    },
)
