# Third-party material in BizToolbox OSS Linux images

Use the installed packages to identify the components in this image. The accompanying worker-linux-amd64.csv lists build inputs for all variants. An optional dependency can appear in the lock even when absent from the image.

## Spreadsheet conversion

xlwt 1.3.0 is distributed as an unmodified wheel. Its source distribution contains multiple notices covering different parts of the project, including pyExcelerator and pyXLWriter-derived material. See [licenses.rst](xlwt-1.3.0/licenses.rst) and /usr/share/common-licenses/LGPL-2.1. The notices are copied verbatim from xlwt-1.3.0/docs/licenses.rst in the [source archive](https://files.pythonhosted.org/packages/06/97/56a6f56ce44578a69343449aa5a0d98eefe04085d69da539f3034e2cd5c1/xlwt-1.3.0.tar.gz) with SHA-256 c59912717a9b28f1a3c2a98fd60741014b06b043936dcecbc113eaaada156c88.

## Optional document conversion

LibreOffice Writer runs as an independent process. See /usr/share/doc/libreoffice-writer/copyright and each installed Debian package's copyright file. The WenQuanYi Zen Hei, DejaVu and OpenSymbol fonts have separate terms. Their notices are in /usr/share/doc/fonts-wqy-zenhei, /usr/share/doc/fonts-dejavu-core and /usr/share/doc/fonts-opensymbol. Common license texts are in /usr/share/common-licenses.

## Optional OCR

RapidOCR 3.10.1 includes code by the RapidOCR Authors and ONNX models packaged from PaddleOCR. The upstream model weights are attributed to Baidu and/or the applicable PaddleOCR rights holders. We redistribute these files unchanged. The accompanying Apache-2.0 license and model attribution are in /usr/local/lib/python3.12/site-packages/rapidocr-3.10.1.dist-info/licenses/ (LICENSE and MODEL_LICENSES.md). Model origins and digests are in rapidocr/default_models.yaml. The three bundled models are PP-OCRv6_det_small, PP-OCRv6_rec_small and ch_ppocr_mobile_v2.0_cls_mobile. The model notice does not cover runtimes, fonts or separate dictionaries.

The image omits three ONNX Runtime demonstration files from onnxruntime/datasets (logreg_iris.onnx, mul_1.onnx and sigmoid.onnx). This packaging change does not alter the OCR weights or inference binaries.

See also the individual Python package license directories and cv2/LICENSE-3RD-PARTY.txt for bundled third-party code. These materials do not imply endorsement by any upstream project.
