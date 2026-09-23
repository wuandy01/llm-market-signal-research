FROM python:3.11-slim

WORKDIR /app

# 先只複製 requirements 檔案再裝套件,是為了讓 Docker 的 layer cache 生效——
# 之後改 market_intel/ 裡的程式碼重新 build 時,只要 requirements.txt 沒變,
# 這一層(裝套件+瀏覽器,最花時間的部分)就不用重跑。
COPY market_intel/requirements.txt market_intel/requirements.txt
RUN pip install --no-cache-dir -r market_intel/requirements.txt \
    && playwright install --with-deps chromium

COPY market_intel/ market_intel/

# 用 ENTRYPOINT 不用 CMD：docker run/compose run 後面接的子指令(scrape、
# ollama-analyze...)會直接接在這個陣列後面,等同在本機打
# `python -m market_intel.run <子指令>`。
ENTRYPOINT ["python", "-m", "market_intel.run"]
