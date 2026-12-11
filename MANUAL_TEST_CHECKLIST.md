# Apex Studio 0.4.0 : checklist de validation manuelle

Étiquette de chaque test : **auto** = couvert par un test automatique ; **visuel** = vérifié par moi sur des rendus ou des captures, pas en cliquant ; **à tester** = jamais exercé à la main. Même les tests « auto » et « visuel » méritent ton œil. Coche la case, note le bug avec la voiture et le circuit.

## Installation

### 1. Installer depuis le ZIP `auto (ligne de commande)`
- Prérequis : Blender 5.3.1
- Étapes : Preferences > Add-ons > Install from Disk
- Attendu : L'onglet Apex Studio apparaît
- [ ] OK   [ ] Bug
- Remarque : 

### 2. Désactiver puis réactiver `auto`
- Prérequis : Extension installée
- Étapes : Décocher puis recocher
- Attendu : Aucune erreur, panneaux de retour
- [ ] OK   [ ] Bug
- Remarque : 

### 3. Mise à jour depuis 0.3.1 `à tester`
- Prérequis : Une scène 0.3.1
- Étapes : Installer 0.4.0, ouvrir la scène
- Attendu : La scène s'anime comme avant ; Create/Rebuild Rig pour les phares escamotables
- [ ] OK   [ ] Bug
- Remarque : 

## Voitures (fonctions antérieures)

### 4. Garage AC `auto + visuel`
- Prérequis : Assetto Corsa
- Étapes : Refresh, choisir dans la grille, Import Car
- Attendu : Voiture riggée, bonne vignette
- [ ] OK   [ ] Bug
- Remarque : 

### 5. Garage FH6 `auto`
- Prérequis : Forza Horizon 6
- Étapes : Refresh, Render Preview, Import Car
- Attendu : Voiture riggée
- [ ] OK   [ ] Bug
- Remarque : 

### 6. Mod protégé `auto`
- Prérequis : Un mod chiffré
- Étapes : Import Car
- Attendu : Refus avec message clair
- [ ] OK   [ ] Bug
- Remarque : 

### 7. Roues de voitures mod `auto (unitaire)`
- Prérequis : ks_toyota_gt86 ou une Mercedes C9
- Étapes : Importer, tourner et braquer
- Attendu : Les quatre roues restent à leur place
- [ ] OK   [ ] Bug
- Remarque : 

### 8. Paint Shop `auto`
- Prérequis : Voiture importée
- Étapes : Pastilles, Cover Skin, Restore Original
- Attendu : Peinture puis retour à l'origine
- [ ] OK   [ ] Bug
- Remarque : 

### 9. Style Lab `auto`
- Prérequis : Voiture importée
- Étapes : Apply Style puis Restore Realistic
- Attendu : Matériaux restaurés
- [ ] OK   [ ] Bug
- Remarque : 

### 10. Rig, portes, roues `auto`
- Prérequis : Voiture riggée
- Étapes : Bouger direction, roues, portes
- Attendu : Mouvements corrects
- [ ] OK   [ ] Bug
- Remarque : 

### 11. Boîte et pédales `auto`
- Prérequis : Voiture avec habitacle
- Étapes : R N 1 2 3, Generate Gear Changes
- Attendu : Levier et rapports cohérents
- [ ] OK   [ ] Bug
- Remarque : 

## Personnages

### 12. Import et détection `auto`
- Prérequis : Dossier de personnages
- Étapes : Scan, Import Character
- Attendu : Squelette reconnu
- [ ] OK   [ ] Bug
- Remarque : 

### 13. Conducteur et passagers `auto + visuel`
- Prérequis : Voiture + 2 persos
- Étapes : Seat Character x2
- Attendu : Mains au volant, pas de traversée majeure
- [ ] OK   [ ] Bug
- Remarque : 

### 14. Corrections de pose `auto`
- Prérequis : Perso assis
- Étapes : Déplacer une cible, Save, re-asseoir
- Attendu : Correction conservée
- [ ] OK   [ ] Bug
- Remarque : 

### 15. Curseurs à 0 `auto`
- Prérequis : Perso assis
- Étapes : Mettre une main à 0 et l'animer
- Attendu : Apex n'écrase pas tes clés
- [ ] OK   [ ] Bug
- Remarque : 

### 16. Qualité du mouvement sur une pente `à tester`
- Prérequis : Exercice 2
- Étapes : Regarder mains et tête en montée et en dévers
- Attendu : Pas de saut visible
- [ ] OK   [ ] Bug
- Remarque : 

## World Studio

### 17. Liste, recherche, favoris `auto`
- Prérequis : Assetto Corsa
- Étapes : Refresh Tracks, chercher, étoile
- Attendu : Liste filtrée, favori retenu après redémarrage
- [ ] OK   [ ] Bug
- Remarque : 

### 18. Layouts `auto`
- Prérequis : Circuit à plusieurs tracés
- Étapes : Changer Layout, importer
- Attendu : Le bon tracé
- [ ] OK   [ ] Bug
- Remarque : 

### 19. Estimation et import `auto + visuel`
- Prérequis : ks_barcelona
- Étapes : Estimate, Import Track
- Attendu : Chiffres proches, circuit visible
- [ ] OK   [ ] Bug
- Remarque : 

### 20. Annuler un import (Échap) `à tester (générateur testé, pas la touche)`
- Prérequis : Grosse map
- Étapes : Import Track puis Échap
- Attendu : Rien ne reste dans la scène
- [ ] OK   [ ] Bug
- Remarque : 

### 21. Barre de progression `à tester`
- Prérequis : Grosse map
- Étapes : Import Track
- Attendu : Progression lisible, Blender répond
- [ ] OK   [ ] Bug
- Remarque : 

### 22. Import par zone / catégories `auto`
- Prérequis : Grosse map
- Étapes : Area, Road Only, No Vegetation
- Attendu : Moins d'objets et de mémoire
- [ ] OK   [ ] Bug
- Remarque : 

### 23. Remove Track garde tes objets `auto`
- Prérequis : Circuit importé + un cube à toi dans Apex World
- Étapes : Remove Track
- Attendu : Le cube reste
- [ ] OK   [ ] Bug
- Remarque : 

### 24. Collisions `auto`
- Prérequis : Collision Meshes coché
- Étapes : Importer
- Attendu : Collection masquée au rendu
- [ ] OK   [ ] Bug
- Remarque : 

### 25. Circuit chiffré `auto`
- Prérequis : shuto_revival_project_beta
- Étapes : Import Track
- Attendu : Refus avec message
- [ ] OK   [ ] Bug
- Remarque : 

### 26. Matériaux (verre, grillage, végétation) `visuel`
- Prérequis : Circuit importé
- Étapes : Regarder de près en Material et Rendered
- Attendu : Pas de transparence cassée
- [ ] OK   [ ] Bug
- Remarque : 

### 27. Ciels, route mouillée, restauration `auto`
- Prérequis : Circuit importé
- Étapes : 5 préréglages puis corbeille
- Attendu : Ta scène d'origine revient
- [ ] OK   [ ] Bug
- Remarque : 

### 28. Lampes du décor `auto`
- Prérequis : Circuit avec lampadaires
- Étapes : At Lamp Meshes, Along Path, corbeille
- Attendu : Lampes près de la voiture, nombre limité
- [ ] OK   [ ] Bug
- Remarque : 

### 29. Styles d'environnement `auto + visuel`
- Prérequis : Circuit + voiture + perso
- Étapes : Anime, Manga, Retro, Night Cinematic, Realistic
- Attendu : Matériaux restaurés, perso intact
- [ ] OK   [ ] Bug
- Remarque : 

### 30. Voiture sur un spawn `auto`
- Prérequis : Circuit importé
- Étapes : Place Car on Spawn
- Attendu : Posée sur la route, bien orientée
- [ ] OK   [ ] Bug
- Remarque : 

## Conduite sur la route

### 31. Dessiner un trajet à la souris `à tester`
- Prérequis : Circuit + voiture
- Étapes : Draw Driving Path, 6 points, Entrée
- Attendu : La courbe colle à la route
- [ ] OK   [ ] Bug
- Remarque : 

### 32. Snap, Undo, Offset `auto`
- Prérequis : Trajet dessiné
- Étapes : Snap Now, Undo Snap, Height Offset
- Attendu : Courbe projetée puis restaurée
- [ ] OK   [ ] Bug
- Remarque : 

### 33. Pentes et dévers `auto + visuel`
- Prérequis : trento-bondone
- Étapes : Bake, lire l'animation
- Attendu : Roues au sol, pas d'à-coups
- [ ] OK   [ ] Bug
- Remarque : 

### 34. Ponts et tunnels `auto (c1-midnight, ligne IA)`
- Prérequis : Trajet dessiné sous un pont
- Étapes : Snap
- Attendu : Le trajet reste sur le bon niveau
- [ ] OK   [ ] Bug
- Remarque : 

### 35. Surface choisie à la main `à tester`
- Prérequis : Deux routes superposées
- Étapes : Selected Meshes Only, Snap
- Attendu : Seule la route choisie compte
- [ ] OK   [ ] Bug
- Remarque : 

### 36. Ligne IA et voie des stands `auto`
- Prérequis : ks_barcelona
- Étapes : Import Racing Line / Pit Lane, portion, inverse
- Attendu : Courbe éditable correcte
- [ ] OK   [ ] Bug
- Remarque : 

### 37. Éditer la courbe puis re-bake `à tester`
- Prérequis : Ligne IA
- Étapes : Edit Path, déplacer des points, Bake
- Attendu : Aucun doublon, nouveau trajet suivi
- [ ] OK   [ ] Bug
- Remarque : 

### 38. Événements `auto`
- Prérequis : Trajet
- Étapes : Speed, Braking, Drift, Stop
- Attendu : Comportements aux bons endroits
- [ ] OK   [ ] Bug
- Remarque : 

### 39. Marche arrière `visuel`
- Prérequis : Après bake
- Étapes : R puis Offset Factor à rebours
- Attendu : Roues et feux de recul cohérents
- [ ] OK   [ ] Bug
- Remarque : 

## Lumières du véhicule

### 40. Création et interrupteurs `auto`
- Prérequis : Voiture riggée
- Étapes : Create Vehicle Lights, chaque bouton
- Attendu : La bonne lampe s'allume
- [ ] OK   [ ] Bug
- Remarque : 

### 41. Stop et recul automatiques `auto + visuel`
- Prérequis : Trajet avec freinage
- Étapes : Bake, lire
- Attendu : Stop au freinage, recul en R
- [ ] OK   [ ] Bug
- Remarque : 

### 42. Désactiver un automatisme `auto`
- Prérequis : Idem
- Étapes : Brake from Braking à 0 puis clé manuelle
- Attendu : Tes clés gagnent
- [ ] OK   [ ] Bug
- Remarque : 

### 43. Clignotants et warnings `à tester`
- Prérequis : Lumières créées
- Étapes : Keyframer et lire
- Attendu : Clignotement régulier
- [ ] OK   [ ] Bug
- Remarque : 

### 44. Phares escamotables `à tester`
- Prérequis : ks_mazda_miata
- Étapes : Pop-ups with Headlights à 1, codes
- Attendu : Les phares se lèvent
- [ ] OK   [ ] Bug
- Remarque : 

### 45. Corrections enregistrées `auto`
- Prérequis : Lumières créées
- Étapes : Déplacer, Save, recréer, reset
- Attendu : Retenues puis annulées
- [ ] OK   [ ] Bug
- Remarque : 

### 46. Éclairage réel de la route `visuel`
- Prérequis : Scène D
- Étapes : Rendre de nuit
- Attendu : Chaussée, rails et décor éclairés
- [ ] OK   [ ] Bug
- Remarque : 

## Effets, son, caméras, bake

### 47. Fumée et traces en pente `auto`
- Prérequis : Trajet en montée avec drift
- Étapes : Bake
- Attendu : Fumée et traces suivent le sol
- [ ] OK   [ ] Bug
- Remarque : 

### 48. Flammes `auto`
- Prérequis : Voiture
- Étapes : Bake avec changements de rapport
- Attendu : Flammes aux passages
- [ ] OK   [ ] Bug
- Remarque : 

### 49. Son sur un trajet `à tester (écoute)`
- Prérequis : Sound Lab coché
- Étapes : Bake, lire
- Attendu : Régime cohérent avec la vitesse
- [ ] OK   [ ] Bug
- Remarque : 

### 50. Caméras de suivi en altitude `visuel`
- Prérequis : Circuit de montagne
- Étapes : Chaque préréglage
- Attendu : Cadrage sur la voiture
- [ ] OK   [ ] Bug
- Remarque : 

### 51. Bake Everything complet `auto + visuel`
- Prérequis : Voiture, 2 persos, circuit
- Étapes : Bake Everything deux fois
- Attendu : Aucun doublon
- [ ] OK   [ ] Bug
- Remarque : 

### 52. Enregistrer, fermer, rouvrir `auto`
- Prérequis : Scène complète
- Étapes : Sauver, rouvrir
- Attendu : Même animation, même circuit
- [ ] OK   [ ] Bug
- Remarque : 

### 53. Rendu Eevee `visuel`
- Prérequis : Scène H
- Étapes : Render Animation
- Attendu : Vidéo correcte
- [ ] OK   [ ] Bug
- Remarque : 

### 54. Rendu Cycles GPU `à tester (une image CPU vérifiée)`
- Prérequis : Scène D
- Étapes : Cycles, GPU, une image puis une courte séquence
- Attendu : Lumières et matériaux corrects
- [ ] OK   [ ] Bug
- Remarque : 
