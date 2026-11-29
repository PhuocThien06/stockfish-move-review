# Build a directory distribution: no extraction to C: on each launch.
a = Analysis(['stockfish_review.py'], pathex=[],
    binaries=[], datas=[('assets', 'assets'), ('pieces', 'pieces'), ('openings', 'openings')],
    hiddenimports=['windows_capture'], hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=[], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='StockfishReview',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=False, icon='assets/stockfish_review.ico')
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='StockfishReview')
