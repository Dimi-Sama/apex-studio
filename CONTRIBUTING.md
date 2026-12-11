# Contributing

Pull requests are welcome. **Open them against the `dev` branch**; `main` holds
what has been tested.

1. Fork, then branch from `dev`.
2. Keep to the rules in [CLAUDE.md](CLAUDE.md#rules) and the layout in
   [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). They apply to everyone.
3. Run before opening the pull request:

   ```sh
   python3 -m unittest discover -s tests/unit -t .
   blender -b --factory-startup --python-exit-code 1 --python tests/blender/integration.py
   uvx ruff check .
   ```

   Add the Blender suite for the area you touched (see the
   [README](README.md#development)).
4. Say what you tested, on which Blender version and system.

## Never in an issue or pull request

Game models, textures, sounds, tracks or `.blend` files made from them, and
anything that works around a mod's protection. Describe the car or track by name
instead.
