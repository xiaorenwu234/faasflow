FROM workflow_base



RUN apt-get clean
RUN apt-get update
RUN apt-get install -y tesseract-ocr libgl1-mesa-glx

RUN pip3 install --no-cache-dir -i https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple pillow opencv-python pytesseract

COPY main.py /proxy/main.py