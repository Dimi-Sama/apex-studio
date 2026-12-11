# Apex Studio 0.4.0 : le tutoriel complet

Les captures sont de vraies captures de Blender 5.3.1 sous Linux avec cette version. Les panneaux sans rapport
sont masqués pour la lisibilité. Les images montrent des contenus de jeu : garde-les pour toi.

L'ordre conseillé : **circuit → voiture → personnages → trajet → collage à la route → Bake Everything →
retouches à la main → caméra → rendu**.

**Démarrer vite :** [Exercice 1, première animation](#exercice-1--première-animation) ·
[Exercice 2, conduite de nuit](#exercice-2--night-drive) ·
[Exercice 3, flux artistique](#exercice-3--flux-artistique)

---

## 1. Installation et configuration

**But :** installer l'extension et lui indiquer tes dossiers.

1. **Edit > Preferences > Add-ons**, menu en haut à droite, **Install from Disk**, puis
   `apex-studio/dist/apex_studio-0.4.0.zip`. Redémarre Blender si une ancienne version était installée.
2. Déplie **Apex Studio** dans la liste pour voir ses préférences.

![Préférences d'Apex Studio](docs/images/w_01_preferences.jpg)

| Réglage | À mettre |
|---|---|
| Steam Library, Assetto Corsa Folder, Forza Horizon 6 Folder | vide : les jeux sont détectés tout seuls |
| Texture Limit | 2048 (voitures) |
| Character Folder | le dossier de tes personnages |
| Character Textures | `~/Téléchargements/models` |

**Résultat :** un onglet **Apex Studio** apparaît dans la vue 3D (touche `N`).

**Erreurs courantes :** « Assetto Corsa was not found » : renseigne le dossier du jeu (celui qui contient
`content`). **Annuler :** désactive l'extension, tes scènes restent ouvrables.

Tes jeux et tes personnages sont seulement **lus**, jamais modifiés.

## 2. Découverte de l'interface

![L'onglet Apex Studio](docs/images/w_02_overview.jpg)

La flèche montre l'onglet. Les panneaux vont de haut en bas dans l'ordre du travail : Garage, Paint Shop,
Style Lab, Rig, Interior and Gearbox, Vehicle Lights, World Studio, Driving Studio, Driver Studio, VFX,
Sound Lab, Cinematic.

- **Advanced Mode** (en haut du Garage) ajoute les panneaux techniques : Materials, Vehicle, Drive, Capture,
  Diagnostics, options de bake.
- Un bouton grisé explique pourquoi quand tu le survoles.
- **Enregistre ton `.blend` dès le début** : le son est écrit à côté de lui.
- Presque tout se défait avec `Ctrl+Z`.

## 3. Importer une voiture Assetto Corsa

![Garage, Assetto Corsa](docs/images/p_03_garage_ac.png)

1. **Assetto Corsa**. 2. **Refresh** liste les voitures. 3. Recherche (`miata`, `supra`, `e30`).
4. Clique l'image pour ouvrir la grille. 5. **Render Preview** si la voiture n'a pas d'image.
6. **Skin** : la livrée. 7. **Import Car**.

**Résultat :** la voiture est dans la scène, déjà riggée. **Erreurs :** certains mods sont protégés et refusés ;
Apex ne contourne pas les protections. **Annuler :** `Ctrl+Z`, ou supprime la collection `APEX_…`.

## 4. Importer une voiture Forza Horizon 6

![Garage, Forza Horizon 6](docs/images/p_04_garage_fh6.png)

Même chose avec **Forza Horizon 6**. Il n'y a pas de vignettes : **Render Preview** en fabrique une.
**Factory Paint** choisit la teinte d'usine. Le son des moteurs FH6 est protégé : il sera synthétique.

**Erreurs :** roues trop petites ou trop grandes : en mode avancé, règle **Front/Rear Tyre Radius** et réimporte.

## 5. Paint Shop

![Paint Shop](docs/images/p_05_paint_shop.png)

1. **Render This Car** : un rendu de la voiture sans toucher à tes caméras. 2. **Colour**. 3. **Finish**
(brillant, mat, métallisé, nacré). 4. Pastilles : la peinture change tout de suite. 5. **Save as My Paint**.
6. **Restore Original**.

**Cover Skin** coché remplace la livrée ; décoché, la couleur teinte la livrée (une livrée noire reste noire).
Plus bas : seconde couleur, jantes, étriers, vitres.

## 6. Style Lab

![Style Lab](docs/images/p_06_style_lab.png)

1. **Style** : Semi-Stylized, Retro Cel Racer, Manga Street Racer, Clean Anime, Comic Racer, Stylized
Showcase. 2. **Outlines** : épaisseur des contours. 3. **Apply Style** ; **Restore Realistic** annule.

Les matériaux de tes personnages ne sont pas modifiés. Pour styliser un circuit, voir le chapitre 15.

**Style et lumière :** *Toon Lighting* est sur *Automatic*. Avec Eevee, le style suit les vraies lumières :
ciel (jour, couchant, couvert, nuit, pluie), soleil et ombres, lampadaires, phares, avec des reflets sur la
peinture et la route mouillée. Avec Cycles, seule l'ambiance du ciel teinte le style : les lampes sont ignorées.
Une scène stylisée avec une ancienne version garde ses anciens matériaux : refais **Apply Style**.

## 7. Rig et transmission

![Rig](docs/images/p_07_rig.png)

1. **Create / Rebuild Rig** (ton animation est gardée). 2. Contrôles animables : direction, roues, hauteur,
assiette, portes, capot. 3. Interrupteurs de feux. 4. Rayons des roues. 5. **Fix detection** : sélectionne des
meshes puis **Set Wheel**, **Set Part** ou **Set Lamp** quand la détection s'est trompée.

![Interior and Gearbox](docs/images/p_08_gearbox.png)

1. Rapports `R N 1…6` : pose un rapport sur l'image actuelle. 2. **Transmission** (manuelle, séquentielle,
automatique). 3. **Apply Gearbox**. 4. **Shift Style** : Casual, Sport, Race, Missed Shift. 5. **Generate Gear
Changes**. 6. Pédales (la colonne de droite à 1 remplace la valeur générée). 7. Vitres.

**Erreur courante :** dès que tu poses un rapport à la main, tes clés remplacent **tous** les rapports
automatiques. **Clear** revient à l'automatique.

## 8. Importer un personnage

![Driver Studio](docs/images/p_10_seating.png)

1. **Character** : le personnage actif (la pipette prend un perso déjà préparé, par exemple avec Gacha Setup).
2. **Scan Character Folder**. 3. **Import Character**. 4. Détection du squelette : « Rig: …, confidence 100% ».
Si un os est faux, choisis le rôle puis **Use Active Bone**.

**Erreurs :** textures manquantes : règle **Character Textures** et réimporte. Les scripts contenus dans un
`.blend` ne sont pas exécutés.

## 9. Conducteurs et passagers

Même panneau, partie **Seating** : 5. **Seat** (Driver, Front Passenger, Rear Left, Rear Right).
6. **Preset** : conducteur (Relaxed, Sport, Drift, One-Hand, Window Chill, Showcase) ou passager (regarder
dehors, regarder le conducteur, mains sur les genoux, discuter, dormir…). 7. **Hands** et type de volant.
8. **Seat Character** (ou **Apply Seat Settings** pour un perso déjà assis). La croix retire le personnage.

**Erreur :** « Seats cannot be located » : le volant n'a pas été détecté, assigne-le dans *Rig > Fix detection*.

## 10. Correction manuelle des poses

![Corrections](docs/images/p_11_corrections.png)

1. **Show Anchors**. 2. Clique une cible (main, pied, coude, genou), puis déplace-la (`G`) ou tourne-la (`R`).
3. **Save** retient la correction pour ce perso dans ce modèle de voiture ; **Reset Pose** l'annule.
4. **Left/Right Hand Reach** : crée une sphère à poser sur un bouton, à l'image voulue.

## 11. Animation personnalisée du personnage

![Driving Animation](docs/images/p_11b_driving_animation.png)

1. Plage d'images. 2. **Animate from Car**. 3. **Apex control** : mets une main, un pied, le torse ou la tête à
**0** et Apex n'y touche plus : tu l'animes toi-même, ces curseurs se keyframent. 4. **Re-bake** écrit des
images-clés ; **Back to Live** revient en arrière. 5. **Bake All Seated** traite tous les occupants.
**Face**, **Hands**, **Shifter**, **Feet** ajoutent des caméras d'habitacle.

## 12. Importer un circuit Assetto Corsa

![World Studio](docs/images/p_12_world_browser.png)

1. **Refresh Tracks** lit `content/tracks` (officiels et mods). 2. Recherche par nom, dossier, pays ; l'étoile à
droite n'affiche que les favoris. 3. Le circuit ; l'étoile le met en favori. 4. **Layout**. 5. **Import** :
Full Map, Road Only, No Vegetation ou Custom. 6. **Textures** : 512 à 4096, ou d'origine. 7. **Estimate** puis
**Import Track** (`Échap` annule proprement). 8. Rapport : objets, triangles, ce qui est laissé de côté et
pourquoi. 9. **Import Options**.

**Résultat :** une collection **Apex World** rangée en Road, Terrain, Buildings, Vegetation, Props, Barriers,
Lights, Other, Collision et Spawn Points.

![Circuit importé](docs/images/w_13_imported_track.jpg)

Le classement vient d'abord des données physiques du jeu, puis du shader, puis du nom : il peut se tromper.
Tu peux déplacer un objet d'un dossier à l'autre.

**Erreurs :** « This track is protected » : le mod est chiffré, sa géométrie visible est un leurre ; Apex le
refuse. « … is not installed » : le circuit cite un fichier absent, le reste s'importe.

## 13. Choisir les layouts

Le menu **Layout** liste les tracés déclarés (par exemple *Barcelona - GP*). La vignette, la longueur et les
stands changent avec lui. **Import Track** remplace le circuit déjà importé ; **tes propres objets sont
conservés**, même ceux que tu as rangés dans Apex World.

![Circuit importé : le panneau](docs/images/p_13_imported_track.png)

1. L'œil masque ou affiche une catégorie. 2. **Spawn** : grille, stands, hotlap. 3. **Place Car on Spawn** (ou
au curseur 3D, posée sur la route). 4. **Remove Track** n'enlève que le circuit.

## 14. Optimiser une grosse map

![Options d'import](docs/images/p_14_import_options.png)

- **Area** : *Around the Grid*, *Around the Pits*, *Along the Racing Line*, *Around 3D Cursor*, avec un rayon.
- La liste des fichiers permet d'en décocher.
- **Road Only** ou **No Vegetation**, textures 512 ou 1024.
- **Estimate** avant d'importer.

Mesuré sur la machine de référence (Ryzen 7 7800X3D, 32 Go) :

| Cas | Triangles | Import | RAM max | Fichier |
|---|---|---|---|---|
| LA Canyons complet, textures d'origine | 11,7 M | 23 s | 8,8 Go | 550 Mo |
| LA Canyons, Road Only | 2,4 M | 3 s | 2,9 Go | 84 Mo |
| Nordschleife complet, 1024 | 6,4 M | 14 s | 5,9 Go | 262 Mo |
| Nordschleife, 500 m autour de la grille | 0,7 M | 2 s | 3,0 Go | 43 Mo |
| GTA V (mod), 700 m autour du curseur | 22,8 M | 59 s | 15 Go | 981 Mo |
| GTA V (mod), 300 m autour du curseur | 11,3 M | 27 s | 8,5 Go | 485 Mo |

La GTA V entière est estimée à 50,8 M de triangles et 12 Go : **ne l'importe pas en entier**.

**À savoir :** une zone garde entiers les gros meshes qui la touchent, et le bord de la zone montre le vide.
Rien n'est décimé automatiquement.

## 15. Matériaux et styles de l'environnement

![Ciel, lampes et style](docs/images/p_15_sky_and_style.png)

1. **Sky** : Daylight, Sunset, Overcast, Night, Night Rain. 2. **Ambient**. 3. **HDRI** perso (remplace le
ciel). 4. **Wet Road**. 5. **Apply Lighting** ; la corbeille remet ta scène comme avant. 6. Puissance des
lampes.

![Lampes et style](docs/images/p_15b_lamps_and_style.png)

1. Le préréglage. 2. **Apply Lighting**. 3. **At Lamp Meshes** : de vraies lumières sur les lampadaires nommés
comme tels, près de la voiture, avec une limite. 4. **Along Path** : une lampe tous les N mètres. 5. **Apply
To** : Vehicles, Environment ou Both. 6. **Style** : Realistic, Anime, Manga, Retro Cel-Shading, Night
Cinematic. 7. **Apply Style**.

**Annuler :** choisis *Realistic* puis **Apply Style** (les matériaux d'origine reviennent). Realistic ne change
pas le ciel : réapplique un préréglage. Les effets CSP (shaders du patch) ne sont pas convertis.

## 16. Créer un trajet

![Driving Studio](docs/images/p_16_path_and_events.png)

1. **Draw Driving Path** : clique les points sur la route. `Retour arrière` enlève le dernier, `Entrée` valide,
`Échap` annule.
2. Découpe le trajet en parties : clique un bouton, puis clique **sur le trajet** dans la vue 3D.
   - **Accelerate**, **Brake**, **Drift** : un clic au début de la partie, un clic à la fin.
   - **Stop**, **Set Speed** : un seul clic.
3. La fenêtre de réglage s'ouvre : vitesse en km/h, angle du drift...
4. La liste sous les boutons permet de modifier ou supprimer chaque partie.
5. **Preview Drive**, puis **Bake Everything**.

Une vitesse reste jusqu'à ce qu'une autre partie la change : après un freinage à 60, la voiture reste à 60 tant
que tu ne remets pas une accélération.

**Reach It In s** (accélération) : `0` = la vitesse est atteinte à la fin de la partie. `2.5` = vitesse atteinte
en 2,5 s. Pour un **drag** : coche **Standing Start**, marque **Accelerate** au début, mets la vitesse max et
`2.5` dans **Reach It In s**.

Si le trajet est trop court pour la vitesse demandée, le message sous les boutons l'indique.

Pour dessiner, regarde d'en haut (`7` du pavé numérique). **Standing Start** part à l'arrêt, **Closed Loop**
referme la boucle.

**Enchaîner plusieurs tracés :** **Continue Path** reprend à la fin du tracé. Clique la suite puis `Entrée`,
autant de fois que tu veux. Les événements déjà posés restent au même endroit. Une boucle fermée ne peut pas
être continuée.

**Déplacer la voiture :** pendant qu'elle roule, c'est le tracé qui décide de sa position. Pour partir
d'ailleurs, déplace ou tourne la voiture puis **Draw Driving Path** : le nouveau tracé part de là, dans son
sens. Pour corriger le trajet existant, utilise **Edit Path**.

## 17. Projeter le trajet sur la route

Avec un circuit importé, **Snap to Road** colle le trajet dessiné : montées, descentes, dévers, ponts et
tunnels (il reste sur le niveau où il se trouve). La courbe reste éditable.

- **Snap Now** après avoir bougé des points.
- **Height Offset** : décale verticalement.
- **Follow Banking** : la voiture penche avec la route.
- **Undo Snap** : retrouve la courbe d'avant.
- **Selected Meshes Only** : ne projette que sur les meshes sélectionnés (utile entre deux niveaux).

**Erreur :** « samples missed » : le trajet sort de la route à ces endroits ; déplace les points.

## 18. Importer les lignes IA

![Route et ligne IA](docs/images/p_18_ai_line.png)

1. **Snap Path to Road**. 2. **Undo Snap**. 3. **Height Offset**. 4. **Follow Banking**. 5. **From % / To %** :
ne garder qu'une portion. 6. **Reverse Direction**. 7. **Simplify** : plus grand = moins de points à éditer.
8. **Import Racing Line**. 9. **Import Pit Lane**.

**Résultat :** une courbe normale, modifiable, avec la voiture placée au départ. **Erreur :** certains mods
livrent un fichier IA vide ; il est refusé avec un message.

## 19. Vitesse, drift, freinage, arrêt

| Bouton | Effet |
|---|---|
| **Add Speed Point** | vitesse à atteindre (km/h) à cet endroit |
| **Add Braking Zone** | ralentit jusqu'à une vitesse de sortie |
| **Add Drift Zone** | angle (positif = gauche), fumée, frein à main en entrée |
| **Add Stop Point** | arrêt de X secondes, puis redémarrage (**Drive On**) ou fin |

La position est en pourcentage du trajet. En pente, la distance roulée suit la pente. **La conduite est
cinématique** : pas de simulation physique, aucune adhérence calculée.

**Marche arrière :** après le bake, mets-toi à l'image voulue, clique **R** (chapitre 7), puis anime
`Offset Factor` de la contrainte `APX_Path` sur `CTRL_Master` à rebours (chapitre 25).

## 20. Les lumières

![Vehicle Lights](docs/images/p_20_lights.png)

1. **Create Vehicle Lights** : de vraies lumières qui éclairent la route, les murs, les tunnels et les autres
voitures. 2. Interrupteurs, keyframés à l'image courante : codes, pleins phares, position, antibrouillard,
clignotants, warnings, stop, recul. 3. Automatismes : stop au freinage, recul avec la marche arrière, phares
escamotables avec les codes (désactivables). 4. **Corrections** : puissance de chaque lampe ; l'appareil photo
la sélectionne pour la déplacer. 5. **Save Corrections** : retenues pour ce modèle. 6. **Remove**.

Sans mesh de phare reconnu, la position est estimée (le message le dit). **Près de la voiture, la route peut
paraître brûlée** au crépuscule : baisse la puissance des *head*. Une vieille scène doit refaire **Create /
Rebuild Rig** pour les phares escamotables automatiques.

## 21. VFX

![VFX](docs/images/p_21_vfx.png)

1. Réaliste ou stylisé. 2. Type (fumée, poussière…). 3. Quand l'effet se déclenche, traces de pneus.
4. **Generate Tyre Effect**. 5. Flammes d'échappement.

Bake Everything les gère déjà. Fumée et traces suivent la pente. **Clear Effects** enlève tout.

## 22. Sound Lab

![Sound Lab](docs/images/p_22_sound_lab.png)

1. Source du son. 2. Point d'écoute, Doppler, surface. 3. Mixage. 4. Plage et format. 5. **Preview 4 s** ou
**Bake Audio** (le son va dans le Sequencer).

**Pour que Bake Everything fasse aussi le son,** coche **Sound Lab** dans **Bake Options** (mode avancé) : il
est décoché par défaut. **Erreur :** « Save the .blend file first » : `Ctrl+S`.

## 23. Caméras et éclairage

![Cinematic](docs/images/p_23_cameras.png)

1. Préréglage (Front/Rear/Side Rolling, Chase, Low Bumper, Wheel, Interior, Driver POV, Dashboard, Orbit,
Roadside, Showroom, Drift Tracking). 2. **Add Camera**. 3. Objectif, profondeur de champ, secousses, retard de
suivi. 4. **Apply to Active Camera**. 5. **Create Studio Lighting** (pour une scène sans circuit).

En virage serré, une caméra loin devant peut finir dans un arbre ou un mur : rapproche-la.

## 24. Bake Everything

**Bake Everything** (panneau Driving Studio) calcule dans l'ordre : mouvement du véhicule, intérieur,
personnages, effets, son. `Échap` arrête entre deux étapes. Tu peux relancer sans créer de doublons.

**Après toute modification** du trajet, des événements ou des persos, relance-le. Le message en dessous donne
la distance, la durée et la vitesse maximale.

![Scène après Bake Everything](docs/images/r_workflow.jpg)

## 25. Retoucher l'animation à la main

![Graph Editor](docs/images/w_25_manual_edit.jpg)
![Dope Sheet](docs/images/w_25b_dope_sheet.jpg)

Tout est en images-clés ou en curseurs Blender normaux :

| Quoi | Où |
|---|---|
| Position sur le trajet (rythme) | os `CTRL_Master`, contrainte `APX_Path`, `Offset Factor` |
| Drift | os `CTRL_Drift` |
| Direction, assiette, portes, feux | propriétés de l'objet rig (panneau Rig) |
| Main, pied, tête d'un perso | curseur à 0, puis anime son squelette |
| Pédales, rapports | colonne « manual » du panneau Interior |
| Caméra | objet caméra, ses images-clés |

Un nouveau Bake réécrit ce qu'il avait généré : garde tes retouches pour la fin, ou travaille dans une copie
du fichier. Les valeurs *manual* et les curseurs à 0 sont respectés par le bake.

## 26. Rendu final, Eevee et Cycles

![Rendu](docs/images/w_26_render.jpg)

1. `0` du pavé numérique pour cadrer, `Espace` pour lire.
2. **Render Properties** : *Eevee* (rapide) ou *Cycles* (plus beau, beaucoup plus lent ; choisis ta carte dans
   **Preferences > System**).
3. **Output** : dossier, **FFmpeg Video**, conteneur MPEG-4, codec H.264, **Audio Codec AAC** pour le son.
4. **Render > Render Animation** (`Ctrl+F12`).

De nuit avec beaucoup de lampes, « Shadow buffer full » signifie des ombres manquantes : monte **Shadow Pool
Size** ou réduis le nombre de lampes.

## 27. Résolution des problèmes

![Diagnostics](docs/images/p_27_diagnostics.png)

| Problème | Solution |
|---|---|
| Aucun circuit listé | Assetto Corsa non détecté : préférences |
| « This layout declares no such point » | choisis une autre **Area** (3D Cursor) |
| Carte trop lourde, Blender ferme | Estimate, zone plus petite, textures 512 |
| La voiture flotte ou s'enfonce | **Snap Now**, ou Height Offset |
| La voiture prend le mauvais niveau | sélectionne la bonne route, *Selected Meshes Only* |
| La voiture traverse un mur | un trajet n'évite rien : déplace les points |
| Nuit trop noire | **Create Vehicle Lights**, lampes, **Ambient** |
| Les mains ne touchent pas le volant | moins de *Recline*, ou déplace la prise |
| Aucun changement de vitesse | trajet trop court ou trop lent |
| « Save the .blend file first » | `Ctrl+S` |

En mode avancé, **Diagnostics > Write Report** écrit un rapport dans l'éditeur de texte.

## 28. Limites connues

- Pas de simulation physique ni de collisions : le trajet est suivi tel quel.
- La suspension est visuelle.
- Les effets CSP, les objets dynamiques et les animations de circuit ne sont pas importés.
- Les circuits chiffrés sont refusés.
- Le classement en catégories est une estimation.
- Les lampes du décor ne sont créées que sur demande, près de la voiture.
- Cheveux et vêtements peuvent traverser le décor.
- La capture en direct depuis un jeu lancé n'a jamais été testée.
- Testé uniquement sous CachyOS Linux, Blender 5.3.1, RTX 5080. Pas de Windows.

Les résultats attendus des rendus de démonstration :

![Import de circuit](docs/images/r_track.jpg)
![Route de montagne](docs/images/r_mountain.jpg)
![Ligne IA et drift](docs/images/r_drift.jpg)
![Nuit](docs/images/r_night.jpg)
![Freinage](docs/images/r_brake.jpg)
![Style anime](docs/images/r_anime.jpg)

---

## Exercice 1 : première animation

**Objectif :** une voiture, un personnage, un trajet simple, un rendu. Environ 15 minutes.

1. Nouveau fichier, supprime le cube, `Ctrl+S`.
2. **Garage** : importe `ks_mazda_miata`.
3. **Driver Studio** : Scan, Import Character, *Seat* Driver, preset Relaxed, **Seat Character**.
4. Vue de dessus (`7`). **Driving Studio > Draw Driving Path** : 4 points, `Entrée`.
5. **Bake Everything**.
6. **Cinematic** : *Front Rolling*, **Add Camera**, puis **Create Studio Lighting**.
7. `Espace` pour vérifier, puis `Ctrl+F12` (chapitre 26).

**Réussi si :** les roues tournent, le perso tient le volant, la caméra suit.

## Exercice 2 : Night Drive

**Objectif :** conduite de nuit sur un circuit, avec conducteur et passager.

1. **World Studio** : `Black Cat County`, layout long, textures 1024, **Import Track**.
2. Importe une voiture, choisis un **Spawn**, **Place Car on Spawn**.
3. Assieds un conducteur et un passager (preset *Looking Outside*).
4. **Create Vehicle Lights**, active **Low Beam**.
5. **Sky : Night**, **Apply Lighting**.
6. **Road and Racing Line** : From 2 %, To 8 %, **Import Racing Line**.
7. Ajoute une zone de freinage, puis **Bake Everything**.
8. Caméra **Chase**, vérifie avec `Espace`, rends.

**Réussi si :** les phares éclairent la chaussée et les stops s'allument au freinage.

## Exercice 3 : flux artistique

**Objectif :** générer une base, puis la retoucher toi-même.

1. Reprends l'exercice 1 ou 2 et enregistre une copie.
2. **Rythme :** Graph Editor, courbe `Offset Factor`, ralentis une portion.
3. **Pose :** mets la main droite à 0 (chapitre 11) et fais saluer le personnage avec 3 images-clés.
4. **Regard :** keyframe **Look** et **Head Tilt**.
5. **Caméra :** ajoute une caméra *Roadside* et anime sa focale.
6. **Feux :** keyframe un appel de phares avec **High Beam** (activé puis désactivé).
7. Rends. Ne relance pas Bake Everything après l'étape 2, sinon le rythme est recalculé.

**Réussi si :** tes images-clés sont visibles et le reste de l'animation est intact.
