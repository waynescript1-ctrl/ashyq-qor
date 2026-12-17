# Watch-only zecd for `docker compose up`: the same zecd binary as infra/docker-compose.yml, on a
# busybox base so a tiny entrypoint can create the wallet from the PUBLIC viewing key on first start.
FROM ghcr.io/zecrocks/zecd@sha256:37ad8a80db6e68931e172eb828066c8948c06404b081943955b00c9febf17e29 AS zecd
FROM busybox:1.37@sha256:5b0da975d434fb4475a57a353c505122dffbe8b066b7414a3a4391e20bc41028
COPY --from=zecd /usr/local/bin/zecd /usr/local/bin/zecd
COPY --from=zecd /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
COPY entrypoint.sh /entrypoint.sh
ENTRYPOINT ["/bin/sh", "/entrypoint.sh"]
