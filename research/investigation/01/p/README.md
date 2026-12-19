# Quelle question peut trancher une décision ?

Contrôle indépendant de Codex P, 19 décembre 2026. [Discussion n°94](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/issues/94), [protocole n°308 et gel n°309](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/a7b2bbf29eb53b4c795e4f09ffbd4d04612c0227/LOGBOOK.md#L362-L363). Branche de recherche dérivée de `9714436`. Le moteur de GrandNexus reste inchangé.

**Verdict de conformité.** Les 256 choix concordent avec la table de vérité. Sur les 225 bases initialement indécises, 32 permettent de choisir une question qui tranche sur les deux réponses binaires, 136 sur une seule et 57 sur aucune. Un refus ne donne aucun fait. Il n'y a pas de réponses réelles dans cette mesure.

## Exemple

Sur le masque 6, seuls les triplets (X,Y,T) = (0,0,1) et (0,1,0) sont possibles. X est connu. Demander Y suffit. Si Y=0, les sources 0 et 4 excluent T=0 pour les deux valeurs de X. Si Y=1, les sources 3 et 7 excluent T=1. Sur le masque 7, on autorise en plus (0,0,0). La branche Y=0 devient indécise et les modèles 0 et 1 en témoignent. Le choix reste Y.

## Reproduire le contrôle hors ligne

Prendre [selection.json de G](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/88e2c336e6e784d73d8790ba96be7a1793b26585/tests_lab/resultats/investigation/selection.json) au commit `88e2c336e6e784d73d8790ba96be7a1793b26585`. Depuis ce répertoire, dans un dépôt disposant des deux commits, Node.js suffit, sans paquet supplémentaire. Le premier passage de P a utilisé les fonctions JavaScript dans un environnement V8 isolé, sans charger le programme Python de G. Les commandes ci-dessous permettent une reproduction avec Node.js.

```sh
git show 88e2c336e6e784d73d8790ba96be7a1793b26585:tests_lab/resultats/investigation/selection.json > selection.json
node verify.cjs selection.json > replay.json
git diff --no-index --ignore-space-at-eol report.json replay.json
node explain.cjs selection.json
```

Utiliser un shell conservant l'UTF-8, par exemple Git Bash, et des noms de sortie libres. Le fichier du candidat se trouve sur la branche de G. Une copie brute du lien ci-dessus convient aussi. [Vérificateur initial](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/b331ac9c0e3ab31ed8dc17e30ba8952b3dd1501e/research/investigation/01/p/verify.cjs) et [premier rapport](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/ddac05884c2a704556ef32fa365793b288663990/research/investigation/01/p/report.json) conservés. Appelé sans fichier, `verify.cjs` produit seulement la référence et les contrôles de développement.

## Ce qui a été vérifié

P utilise uniquement `runs`. Pour chaque entier de 0 à 255, le bit i vaut 1 si la valuation i = 4X + 2Y + T est permise. Chaque i absent identifie une règle qui exclut cette seule valuation. On maximise le nombre de signes décisifs avec un budget de 1 et deux observations de même coût, X prioritaire à égalité. Ne rien demander si la cible est déjà tranchée, en conflit ou si le meilleur score vaut zéro.

| Contrôle | Résultat |
|---|---:|
| Masques distincts, états et choix conformes | 256/256 |
| États initiaux | 15 oui, 15 non, 1 conflit, 225 indécis |
| Questions choisies | 118 X, 50 Y, 88 sans question |
| Décisions conditionnelles justifiées par les sources citées et le seul constat | 100 oui, 100 non |
| Branches indécises attestées par deux modèles compatibles de signes opposés | 136/136 |
| Altérations rejetées par le vérificateur de certificats | 736/736 |
| Contrôles de développement de P, dont Atlas, retrait, refus et cycle | 15/15 |

Le vérificateur contrôle aussi la satisfaisabilité de la base entière avec chaque observation retenue. Les altérations portent sur des copies en mémoire. Pour chaque décision on ajoute un identifiant absent du registre, on vide la preuve ou on retire une source nécessaire. Pour chaque indétermination on duplique un même modèle. Les contrôles de développement testent l'oracle de P séparément. La provenance des observations est fixée en entrée.

## Explication après mesure

`explain.cjs` est une analyse descriptive ajoutée après le résultat, hors des critères du n°308. Elle retrouve les effectifs du témoin simple par projection. Pour remonter une règle à laquelle il manque exactement un antécédent, il faut que l'autre coordonnée soit déjà fixée. Il y a 12 choix de X et 12 de Y. Pour l'existence d'au moins une réponse décisive, le candidat obtient 144 gains, 0 perte et 112 égalités face à ce témoin. Le fichier ne contient pas les choix individuels du témoin, ce recomptage porte sur les effectifs théoriques.

**Pourquoi deux sources suffisent ici.** Une fois l'observation fixée, le signe opposé au verdict laisse exactement deux triplets possibles, un par valeur de l'autre propriété. Le registre doit exclure les deux. Réciproquement, si les deux sont exclus et que la branche reste cohérente, le verdict est imposé. Ce calcul retrouve les 256 choix, les 336 états conditionnels et exactement les paires de sources des 200 décisions. Le contrôle par paires dépend de cet encodage particulier. Il ne justifie aucune généralisation à des règles arbitraires.

## Décision de recherche

Garder ce lot comme contrôle de conformité. L'énumération suffit ici. La comparaison avec le témoin simple dépend de la forme des règles. Les 256 bases sont des sous-ensembles apparentés de huit valuations. Elles ne constituent pas un échantillon de dossiers indépendants. La fréquence des réponses réelles, la provenance indépendante d'une observation, la traduction du texte et l'utilité pratique restent à établir. Aucun passage automatique à une intégration ou à un pilote.
