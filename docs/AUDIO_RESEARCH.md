# What the installed games contain (checked 2026-12-10)

## Assetto Corsa
`content/cars/<id>/sfx/<id>.bank` is a RIFF FEV file holding one FSB5 sample
bank. Cars checked: Miata, Supra, E30, AE86, M3 GT2, Panamera, a modded R34:
unencrypted PCM16 with sample names. Apex Studio parses the sample table and
reads those samples into memory when baking.

* Many cars name loops by speed (`4360a`, `6459b_off`, `idle_1332`): usable.
* Some name them by band (`..._onlow`, `..._onhigh`; Maserati Quattroporte):
  no speed is known, so they are not used.
* At least one mod uses Vorbis with unnamed samples: not decoded.
* The FMOD event graph (crossfade curves, filters, automation) is not read.

## Forza Horizon 6
* `media/Audio/EngineSynth/*.zip` holds loops labelled by rpm, but the entries
  are **encrypted** (compression method 22, high entropy even for text files).
  They are not read and no attempt is made to decrypt them.
* `media/Audio/ModularCars/<car>-Engine.xml` / `-Model.xml` are plain XML naming
  the engine family (layout, aspiration), backfire, blow-off and gear sounds.
  Used only to choose a synthetic voice and the transmission type.
* `FMODBanks/*.bank` hold plain FSB5 **Vorbis** effects. Decoding them needs a
  Vorbis header table that is not included; not implemented.

No FMOD runtime or SDK is used or shipped. No game audio is copied into the
repository or the extension.
