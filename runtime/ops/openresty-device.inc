# Bian V5 device paths. Include only inside the trusted TLS server.
location = /bian/discovery/ {
    limit_except GET POST { deny all; }
    client_max_body_size 64k;
    access_log off;
    proxy_cache off;
    proxy_set_header Cookie "";
    proxy_pass http://127.0.0.1:18403/xiaozhi/ota/;
}
location = /bian/device/v1/ {
    limit_except GET { deny all; }
    if ($http_origin != "") { return 403; }
    access_log off;
    proxy_cache off;
    proxy_http_version 1.1;
    proxy_set_header Cookie "";
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Sec-WebSocket-Protocol $http_sec_websocket_protocol;
    proxy_read_timeout 90s;
    proxy_pass http://127.0.0.1:18400/xiaozhi/v1/;
}
location = /bian/hub {
    limit_except GET { deny all; }
    if ($http_origin != "") { return 403; }
    access_log off;
    proxy_cache off;
    proxy_http_version 1.1;
    proxy_set_header Cookie "";
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Sec-WebSocket-Protocol $http_sec_websocket_protocol;
    proxy_read_timeout 90s;
    proxy_pass http://127.0.0.1:18400/bian/hub;
}

