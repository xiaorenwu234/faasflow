# install docker
apt-get update
apt-get install -y \
    ca-certificates \
    curl \
    gnupg \
    lsb-release
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /usr/share/keyrings/docker-archive-keyring.gpg
echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/docker-archive-keyring.gpg] https://download.docker.com/linux/ubuntu \
  $(lsb_release -cs) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io python3-pip
apt-get install wondershaper
# install and initialize couchdb
docker pull couchdb
docker run -itd -p 5984:5984 -e COUCHDB_USER=openwhisk -e COUCHDB_PASSWORD=openwhisk --name couchdb couchdb
pip3 install -r requirements.txt
pip3 install --upgrade pyyaml
python3 couchdb_starter.py
# install redis
docker pull redis
docker run -itd -p 6379:6379 --name redis redis
# run grouping for all benchmarks
cd ../src/grouping
python3 grouping.py video illgal_recognizer fileprocessing wordcount cycles epigenomics genome soykb
export http_proxy=http://192.168.5.58:1080
export https_proxy=http://192.168.5.58:1080
export no_proxy=127.0.0.1,localhost
export HTTP_PROXY=http://192.168.5.58:1080
export HTTPS_PROXY=http://192.168.5.58:1080
export NO_PROXY=127.0.0.1,localhost
# export WASI_SDK_PATH=/root/myFlow/wasi-sdk-29.0-x86_64-linux
# ${WASI_SDK_PATH}/bin/clang++   --target=wasm32   -O3   -nostdlib   -Wl,--no-entry   -Wl,--export-all   -Wl,--allow-undefined   -o main.wasm   main.cpp