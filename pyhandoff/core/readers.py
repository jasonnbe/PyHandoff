"""Known file-reading APIs and their path keyword names, without library imports."""

# Each entry describes the FIRST positional argument. Conditional modes below
# prevent treating output-only calls as reads.
READERS = {}


def register(module, functions, keywords):
    for function in functions.split():
        name = f"{module}.{function}" if module else function
        READERS[name] = frozenset(keywords.split())


register("", "open io.open builtins.open", "file")
register("pygame", "image.load mixer.music.load", "file filename")
register("pygame", "mixer.Sound", "file")
register("pygame", "font.Font", "file name")
register("", "Image.open PIL.Image.open", "fp")
register("PIL.ImageFont", "truetype", "font")
register("cv2", "imread imreadmulti VideoCapture", "filename")
register("cv2.dnn", "readNet readNetFromONNX", "model onnxFile")
register("pandas", "read_csv read_table read_fwf", "filepath_or_buffer")
register("pandas", "read_excel read_html", "io")
register("pandas", "read_xml", "path_or_buffer")
register("pandas", "read_json read_pickle read_sas read_stata read_hdf", "path_or_buf filepath_or_buffer")
register("pandas", "read_parquet read_feather read_orc", "path")
register("numpy", "load fromfile memmap", "file filename")
register("numpy", "loadtxt genfromtxt", "fname")
register("polars", "read_csv read_excel read_parquet read_json read_ndjson read_ipc scan_csv scan_parquet scan_ipc", "source")
register("pyarrow.parquet", "read_table read_metadata ParquetFile", "source where")
register("pyarrow.feather", "read_table read_feather", "source")
register("pyarrow.csv", "read_csv", "input_file")
register("scipy.io", "loadmat", "file_name")
register("scipy.io.wavfile", "read", "filename")
register("scipy.sparse", "load_npz", "file")
register("torch", "load jit.load", "f")
register("torchvision.io", "read_image read_file read_video", "path filename")
register("joblib", "load", "filename")
register("safetensors.torch", "load_file", "filename")
register("safetensors.numpy", "load_file", "filename")
register("onnx", "load load_model", "f")
register("onnxruntime", "InferenceSession", "path_or_bytes")
register("keras.models", "load_model", "filepath")
register("tensorflow.keras.models", "load_model", "filepath")
register("tensorflow.io", "read_file", "filename")
register("imageio", "imread mimread v2.imread v3.imread", "uri")
register("skimage.io", "imread", "fname")
register("matplotlib.pyplot", "imread", "fname")
register("matplotlib.image", "imread", "fname")
register("librosa", "load", "path")
register("soundfile", "read info", "file")
register("torchaudio", "load info", "uri")
register("pydub.AudioSegment", "from_file from_wav from_mp3", "file")
register("openpyxl", "load_workbook", "filename")
register("xlrd", "open_workbook", "filename")
register("docx", "Document", "docx")
register("pptx", "Presentation", "pptx")
register("pypdf", "PdfReader", "stream")
register("PyPDF2", "PdfReader", "stream")
register("pdfplumber", "open", "path_or_fp")
register("fitz", "open", "filename")
register("pymupdf", "open", "filename")
register("xml.etree.ElementTree", "parse", "source")
register("xml.dom.minidom", "parse", "file")
register("lxml.etree", "parse", "source")
register("toml", "load", "f")
register("", "gzip.open bz2.open lzma.open", "filename")
register("", "wave.open", "f")
register("", "zipfile.ZipFile", "file")
register("", "tarfile.open tarfile.TarFile.open", "name")
register("", "codecs.open h5py.File", "filename name")
register("shutil", "copy copy2 copyfile", "src")
register("shutil", "unpack_archive", "filename")
register("fastapi.responses", "FileResponse", "path")
register("starlette.responses", "FileResponse", "path")
register("aiofiles", "open", "file")
register("anyio", "open_file", "file")

# Familiar shorthand retained for snippets without an import statement.
for alias, module in (("np", "numpy"), ("pd", "pandas"), ("pl", "polars")):
    for key, keys in list(READERS.items()):
        if key.startswith(module + "."):
            READERS[alias + key[len(module):]] = keys

MODE_READERS = {
    "open", "io.open", "builtins.open", "codecs.open", "aiofiles.open", "anyio.open_file",
    "gzip.open", "bz2.open", "lzma.open", "wave.open", "zipfile.ZipFile", "tarfile.open",
    "tarfile.TarFile.open", "h5py.File",
}
