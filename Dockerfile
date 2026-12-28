FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# UID が 1000 でないと、多くの Linux で最初の一般ユーザーが所有する ./logs や ./data をマウントしたときに書き込めない
# logs と data を先に作っておかないと、ボリュームなしの起動ではアプリが root 所有の /app に作れず失敗する
RUN groupadd --gid 1000 app \
    && useradd --uid 1000 --gid app app \
    && install --directory --owner app --group app logs data

# root 所有のままだと、umask 077 の環境で clone したソースを app が読めず、起動に失敗する
COPY --chown=app:app src ./src

USER app

CMD ["python", "src/main.py"]
