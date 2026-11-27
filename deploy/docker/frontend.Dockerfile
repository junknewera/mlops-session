FROM alpine:3.22 AS assets
WORKDIR /assets
COPY frontend/index.html frontend/app.js frontend/example.json ./
RUN test -s index.html && test -s app.js && test -s example.json

FROM nginx:1.28-alpine
COPY frontend/nginx.conf /etc/nginx/nginx.conf
COPY --from=assets /assets /srv/www
USER 101:101
EXPOSE 8080
ENTRYPOINT ["nginx", "-g", "daemon off;"]
