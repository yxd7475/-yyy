# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Glass Translator."""
import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, collect_all

# 项目根
ROOT = os.path.abspath(os.path.dirname(SPECPATH))
sys.path.insert(0, ROOT)

# ---- 数据文件 ----
datas = []

# RapidOCR 整包：config.yaml + models/*.onnx + .py 都需要
import rapidocr_onnxruntime as _rapid
rapid_root = os.path.dirname(_rapid.__file__)
for sub in os.listdir(rapid_root):
    full = os.path.join(rapid_root, sub)
    if os.path.isfile(full):
        datas.append((full, 'rapidocr_onnxruntime'))
    elif sub == 'models':
        for fn in os.listdir(full):
            if fn.endswith('.onnx'):
                datas.append((os.path.join(full, fn), os.path.join('rapidocr_onnxruntime', 'models')))
    elif sub == '__pycache__':
        continue
    else:
        # 子目录（utils、ch_ppocr_det 等）：递归收集
        for root2, _, files in os.walk(full):
            rel = os.path.relpath(root2, rapid_root)
            for fn in files:
                if fn.endswith(('.py', '.yaml', '.yml', '.json', '.txt')):
                    datas.append((os.path.join(root2, fn), os.path.join('rapidocr_onnxruntime', rel)))

# PySide6 数据文件 (translations + plugins)
datas += collect_data_files('PySide6', include_py_files=False)

# winocr / winsdk 数据
datas += collect_data_files('winocr')
datas += collect_data_files('winsdk')

# wordninja 词频数据（用于分割粘连英文）
# wordninja 装在 user site-packages，collect_data_files 可能找不到，手动加
try:
    import wordninja as _wn
    _wn_dir = os.path.dirname(os.path.abspath(_wn.__file__))
    _wn_data_dir = os.path.join(_wn_dir, 'wordninja')
    if os.path.isdir(_wn_data_dir):
        for fn in os.listdir(_wn_data_dir):
            datas.append((os.path.join(_wn_data_dir, fn), 'wordninja'))
except Exception as _e:
    sys.stderr.write(f"warn: wordninja data not found: {_e}\n")

# ---- hiddenimports ----
hiddenimports = []
hiddenimports += collect_submodules('winocr')
hiddenimports += collect_submodules('winsdk')
hiddenimports += collect_submodules('rapidocr_onnxruntime')
hiddenimports += [
    'PySide6.QtWidgets',
    'PySide6.QtGui',
    'PySide6.QtCore',
    'keyboard',
    'mss',
    'PIL',
    'requests',
    'win32api',
    'win32con',
    'ctypes.wintypes',
    'wordninja',
]

# ---- 二进制依赖 ----
binaries = []
binaries += collect_data_files('onnxruntime', include_py_files=False)  # 实际是 .pyd/.dll
# 把 onnxruntime 的 .dll 一并拉进来（PyInstaller 通常能自动识别）
import onnxruntime
ort_dir = os.path.dirname(onnxruntime.__file__)
for fn in os.listdir(ort_dir):
    if fn.lower().endswith('.dll'):
        binaries.append((os.path.join(ort_dir, fn), 'onnxruntime'))

# cv2 (OpenCV) 整包：cv2.pyd 是静态构建但加载时依赖 numpy 和子模块完整
# 用 collect_all 一次性收集 datas/binaries/hiddenimports，避免递归加载错误
try:
    cv2_datas, cv2_binaries, cv2_hidden = collect_all('cv2')
    datas += cv2_datas
    binaries += cv2_binaries
    hiddenimports += cv2_hidden
    sys.stderr.write(f"cv2 collect_all: {len(cv2_datas)} datas, {len(cv2_binaries)} binaries, {len(cv2_hidden)} hidden\n")
except Exception as _e:
    sys.stderr.write(f"warn: cv2 collect_all failed: {_e}\n")
    datas += collect_data_files('cv2')
    hiddenimports += collect_submodules('cv2')

# numpy 是 cv2 的硬依赖，必须完整收集
try:
    np_datas, np_binaries, np_hidden = collect_all('numpy')
    datas += np_datas
    binaries += np_binaries
    hiddenimports += np_hidden
    sys.stderr.write(f"numpy collect_all: {len(np_datas)} datas, {len(np_binaries)} binaries\n")
except Exception as _e:
    sys.stderr.write(f"warn: numpy collect_all failed: {_e}\n")


a = Analysis(
    ['run.py'],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        # 排除大型但用不到的库以减小体积
        'matplotlib',
        'pandas',
        'numpy.tests',
        'numpy.testing',
        'numpy.f2py',
        'scipy.tests',
        'torch',
        'torchvision',
        'tensorflow',
        'sklearn',
        'tornado',
        'IPython',
        'notebook',
        'jupyter',
        'streamlit',
        'gradio',
    ],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='GlassTranslator',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,           # 无控制台窗口
    icon=os.path.join(ROOT, 'assets', 'icon.ico') if os.path.exists(os.path.join(ROOT, 'assets', 'icon.ico')) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='GlassTranslator',
)
