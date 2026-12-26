# Build with: pyinstaller traceleaf.spec
a = Analysis(["browser.py"], datas=[("assets", "assets"), ("vendor", "vendor")], excludes=["tkinter"])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Traceleaf", console=False)
COLLECT(exe, a.binaries, a.datas, name="Traceleaf")
