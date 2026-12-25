## Recognition on the asset computer

The laptop reads the camera; local-vision-service on the asset computer (RTX 3060) recognises what is in it. Boxes are drawn on the "Inference Output" video, and what the models say appears under "Neural Logs".

On the asset computer, in `local-vision-service`: add the laptop's address to `VISION_RECEIVERS` in `.env`, then run `make restart` and `make firewall-allow IP=<laptop address>`.

On the laptop, in this project's `.env`:

```
VISION_URL=http://192.168.0.217:8766
VISION_TOKEN=<VISION_TOKEN from local-vision-service/.env>
```

Then run `make rebuild` once. Turning the camera on starts a session, and turning it off ends it. While a session runs, image generation on the asset computer waits.

| Optional setting | Default | Meaning |
|---|---|---|
| `VISION_DETECTOR` | `rfdetr-medium` | draws the boxes; `rfdetr-nano` is faster |
| `VISION_VLM` | `qwen3vl-4b` | answers in words |
| `VISION_TASK` | `describe` | `describe`, `people`, `find`, `count`, `read` or `ask` |
| `VISION_TEXT` | | what to count, or your question for `ask` |
| `VISION_MINUTES` | `60` | how long a session lasts at most |
| `VISION_FPS` | `10` | pictures sent per second |

for testing after ai stream
```ffplay -fflags nobuffer -flags low_delay -probesize 100000 -analyzeduration 0 udp://127.0.0.1:55081```
for testing before ai stream
```ffplay -fflags nobuffer -flags low_delay -probesize 100000 -analyzeduration 0 udp://127.0.0.1:55080```



sudo sysctl -w net.core.rmem_max=10485760
sudo sysctl -w net.core.rmem_default=10485760

ffplay -fflags nobuffer -flags low_delay -probesize 32 -analyzeduration 0 udp://127.0.0.1:55081

for starting stream aot localhost shell
```docker exec -it stream_operations python3 /app/scripts/camera_test.py```
