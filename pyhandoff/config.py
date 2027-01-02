VERSION = "0.5.1"

AUTHOR = "Jasonnbe"

DESCRIPTION = "Python Project Portability Inspector"


# Directories excluded from scanning
IGNORE_DIRS = {
    ".venv",
    "venv",
    "__pycache__",
    ".git",
    ".idea",
    ".vscode",
    "node_modules",
    "build",
    "dist",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox", ".nox", ".ipynb_checkpoints", "__pypackages__", ".eggs", ".pixi",
}


# Import name to distribution name mapping
IMPORT_PACKAGE_MAP = {
    "pdfminer": "pdfminer.six", "odf": "odfpy",
    "serial_asyncio": "pyserial-asyncio",
    "skbuild": "scikit-build",
    "PIL": "pillow",
    "yaml": "pyyaml",
    "sklearn": "scikit-learn",
    "bs4": "beautifulsoup4",
    "dotenv": "python-dotenv",
    "Crypto": "pycryptodome",
    "dateutil": "python-dateutil",
    "serial": "pyserial",
    "flask_sqlalchemy": "flask-sqlalchemy",
    "cv2": "opencv-python", "skimage": "scikit-image", "fitz": "pymupdf",
    "docx": "python-docx", "pptx": "python-pptx", "jwt": "pyjwt",
    "OpenSSL": "pyopenssl", "ldap": "python-ldap", "magic": "python-magic",
    "attr": "attrs", "zmq": "pyzmq", "usb": "pyusb", "win32api": "pywin32",
    "win32com": "pywin32", "win32gui": "pywin32", "win32con": "pywin32",
    "win32process": "pywin32", "pythoncom": "pywin32", "git": "gitpython",
    "discord": "discord.py", "telegram": "python-telegram-bot",
    "MySQLdb": "mysqlclient", "mysql": "mysql-connector-python",
    "rest_framework": "djangorestframework",
    "corsheaders": "django-cors-headers", "decouple": "python-decouple",
    "multipart": "python-multipart", "flask_cors": "flask-cors",
    "flask_login": "flask-login", "googleapiclient": "google-api-python-client",
    "slugify": "python-slugify", "barcode": "python-barcode",
    "Levenshtein": "levenshtein",
    "ruamel": "ruamel-yaml",
    "Cryptodome": "pycryptodomex",
    "pkg_resources": "setuptools", "wx": "wxpython",
    "jose": "python-jose", "bson": "pymongo", "gridfs": "pymongo",
    "mpl_toolkits": "matplotlib", "ffmpeg": "ffmpeg-python",
}

PACKAGE_ALTERNATIVES = {
    "cv2": {"opencv-python-headless", "opencv-contrib-python", "opencv-contrib-python-headless"},
    "psycopg2": {"psycopg2-binary"},
    "tensorflow": {"tensorflow-cpu", "tensorflow-macos", "tensorflow-intel"},
    "onnxruntime": {"onnxruntime-gpu", "onnxruntime-directml"},
    "pygame": {"pygame-ce"},
    "jwt": {"jwt"},
    "PIL": {"pillow-simd"},
    "bs4": {"bs4"},
    "discord": {"py-cord"},
    "ffmpeg": {"python-ffmpeg"},
}
