FROM postgres:16-alpine
RUN apk add --no-cache bash openssl tzdata
ENV TZ=Asia/Shanghai
COPY infra/scripts /scripts
RUN chmod +x /scripts/*.sh
ENTRYPOINT ["/scripts/backup-loop.sh"]
