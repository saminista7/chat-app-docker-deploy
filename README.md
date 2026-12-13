# A chat app, and everything around it

[![ci](https://github.com/saminista7/chat-app-docker-deploy/actions/workflows/ci.yml/badge.svg)](https://github.com/saminista7/chat-app-docker-deploy/actions/workflows/ci.yml)

Writing a chat app takes an afternoon. Running one properly takes more: a reverse proxy, more than one copy of the app, somewhere to keep state, monitoring, and a way to deploy without breaking it.

This repository is a small real-time chat app with all of that around it, on a single machine with Docker Compose. It is the kind of setup a small team would run before they need Kubernetes.

```
browser ──▶ nginx ──▶ app (2 containers) ──▶ Redis
                          │
                          └── metrics ──▶ Prometheus ──▶ Grafana
```

## The one interesting problem

With two copies of the app, two people in the same room can be connected to different containers. A message sent to one container has to reach the browser connected to the other.

Redis solves this. Every message is published to Redis, and every container listens to Redis and forwards messages to its own browsers. The test for this is the first thing the pipeline checks: it connects two users, makes sure they landed on different containers, and sends a message from one to the other.

```
ok: alice on 74b886103037 and bob on 805045331bb4 exchanged a message through Redis
```

## What is in the stack

| Piece | What it does here |
|---|---|
| nginx | The only thing exposed. Spreads connections across the app containers, handles the WebSocket upgrade, rate limits the API, hides `/metrics` from the outside |
| app | FastAPI with WebSockets. Two containers, read-only filesystem, non-root, no Linux capabilities, CPU and memory limits |
| Redis | Passes messages between containers and keeps the last 50 messages per room. Sits on a private network that nginx cannot reach |
| Prometheus | Finds the app containers through Docker's DNS, so new copies are picked up without config changes. Three alert rules |
| Grafana | Starts with the data source and a dashboard already set up |

## Deploying, and rolling back

[scripts/deploy.sh](scripts/deploy.sh) takes an image tag. It starts the new containers, waits for them to be healthy, reloads nginx, and checks the site answers. If any of that fails, it puts the previous tag back.

The pipeline tests this by deploying an image that is not the chat app at all:

```
Deploying broken (currently running: v2)
Deploy of broken failed
Rolling back to v2
Rolled back to v2
```

Then it runs the chat test again to confirm v2 is really serving.

One detail is easy to miss. nginx looks up the app's addresses once, when it starts. After a deploy the containers have new addresses and nginx keeps sending traffic to the old ones, which returns 502. The deploy script reloads nginx for that reason, and there is a comment in the nginx config about it.

## What the pipeline does

1. Lint and unit tests
2. Checks that the Dockerfile, nginx config, Prometheus config and alert rules are all valid
3. Builds the image and scans it for known vulnerabilities
4. Starts the whole stack
5. Two users chat across two containers, the message shows up in history, `/metrics` is not reachable from outside, Prometheus is scraping both containers, Grafana has its dashboard
6. Deploys v2 with the deploy script and tests again
7. Deploys a broken image, checks the script rolled back, and tests again
8. Publishes the image

## Run it yourself

You only need Docker.

```
docker compose up -d --build --wait
```

- Chat: http://localhost:8080 (open it in two tabs)
- Grafana: http://localhost:3000, user `admin`, password `admin`
- Prometheus: http://localhost:9090

Stop it with `docker compose down`. Add `-v` to also delete the chat history.

## Limits

- A deploy restarts the app containers, so connected users are dropped for a few seconds and reconnect. Doing that with no interruption is what my [Kubernetes project](https://github.com/saminista7/k8s-zero-downtime-delivery) is about.
- Everything runs on one machine. If that machine goes down, so does the chat.
- There are no user accounts. Anyone can pick any name.
- There is no HTTPS. On a real server nginx would need a certificate, or sit behind something that has one.
- The alert rules are loaded and checked, but there is no Alertmanager, so nothing is sent anywhere.
