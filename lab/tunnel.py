#!/usr/bin/env python3
"""Provision or host the study dev tunnel using the existing WAM broker."""

import argparse
import json
import os
import subprocess
from urllib.error import HTTPError
from urllib.request import Request, urlopen

SCOPE = "46da2f7e-b5ef-422a-88d4-2a7f9de6a0b2/.default"
API = "https://jpe1.rel.tunnels.api.visualstudio.com/tunnels/study-lab"
VERSION = "api-version=2023-09-27-preview"
CLI = "/root/bin/devtunnel"


def request(token, path="", method="GET", body=None, query=""):
    data = json.dumps(body).encode() if body is not None else None
    req = Request(API + path + "?" + VERSION + query, data=data, method=method,
                  headers={"Authorization": "Bearer " + token,
                           "Content-Type": "application/json"})
    with urlopen(req) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup", action="store_true")
    args = parser.parse_args()
    env = dict(os.environ, ADO_TOKEN_SCOPE=SCOPE)
    mint = subprocess.run(
        ["node", "/workspace/cluster/bin/ado-token.mjs"],
        env=env, capture_output=True, text=True, check=True)
    token = mint.stdout.strip().splitlines()[-1]
    if args.setup:
        try:
            request(token)
        except HTTPError as error:
            if error.code != 404:
                raise
            subprocess.run(
                [CLI, "create", "study-lab", "--allow-anonymous",
                 "--access-token", "-"],
                input=token + "\n", text=True, check=True)
        port = request(token, "/ports/8088", "PUT",
                       {"portNumber": 8088, "protocol": "http"})
        print(json.dumps({"port": port["portNumber"], "protocol": port["protocol"]}))
        return
    tunnel = request(token, query="&tokenScopes=host")
    subprocess.run(
        [CLI, "host", "study-lab", "--access-token", "-"],
        input=tunnel["accessTokens"]["host"] + "\n", text=True, check=True)


if __name__ == "__main__":
    main()
