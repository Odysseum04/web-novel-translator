# Guide utilisateur (sans connaissances techniques)

## 1. Installer

1. Ouvrez la page **Releases** du projet sur GitHub (colonne de droite de la page du projet).
2. Dans la dernière version, téléchargez le fichier qui correspond à votre ordinateur :
   - **Windows** : `WebNovelTranslator-windows.zip`
   - **Mac** : `WebNovelTranslator-macos.zip`
   - **Linux** : `WebNovelTranslator-linux.tar.gz`
3. Décompressez-le (clic droit → *Extraire tout* sous Windows).
4. Double-cliquez sur **WebNovelTranslator**.

Aucune installation de Python ni de quoi que ce soit d'autre n'est nécessaire.

> **Avertissement de sécurité au premier lancement (normal).** Le programme n'est pas signé
> numériquement (c'est payant). Sous Windows : *Informations complémentaires* → *Exécuter quand même*.
> Sous macOS : clic droit sur l'application → *Ouvrir* → *Ouvrir*.

Votre navigateur s'ouvre sur l'interface. Si l'onglet est fermé par erreur, relancez simplement le
programme : il rouvre la même page.

## 2. Obtenir une clé API (une seule fois)

L'application utilise l'IA **Claude** d'Anthropic. Chaque traduction est facturée par Anthropic, à
l'usage (quelques centimes pour plusieurs chapitres avec le modèle recommandé).

1. Créez un compte sur **console.anthropic.com**.
2. Ajoutez un peu de crédit (menu *Billing*, quelques euros/dollars suffisent pour commencer).
3. Menu *API keys* → *Create key* → copiez la clé (elle commence par `sk-ant-`).
4. Dans l'application : **Réglages** → collez la clé → **Tester la clé** → **Enregistrer**.

La clé est conservée dans le coffre de votre système (Gestionnaire d'identifiants Windows, Trousseau
macOS…). Elle n'est envoyée qu'à Anthropic.

## 3. Traduire un livre

1. **Mes livres** : glissez votre fichier `.epub` dans le cadre en pointillés.
2. **Ouvrir** le livre. Choisissez la langue de destination.
3. Cliquez **Test : 3 chapitres** puis **Lancer la traduction**. Regardez le résultat : c'est le moyen
   le plus sûr d'estimer la qualité et le coût avant de faire tout le livre.
4. Satisfait ? **Tout le livre** → **Lancer la traduction**.
5. Quand c'est terminé : **Télécharger l'EPUB**.

Vous pouvez arrêter à tout moment (**Arrêter**) ou fermer l'application : chaque paragraphe traduit
est enregistré immédiatement. En relançant, seul ce qui reste est traduit (et facturé).

## 4. Le glossaire : le secret d'une traduction cohérente

Onglet **Glossaire** du livre : listez les noms de personnages, de lieux, de techniques… avec la
traduction que vous voulez. Ils seront utilisés **toujours de la même façon**, sur tout le livre.
Remplissez-le **avant** une longue traduction.

L'IA propose aussi des termes pendant la traduction (section *Découverts automatiquement*) : cliquez
**Adopter** pour ceux que vous gardez.

## 5. Questions fréquentes

**Les phrases sont-elles coupées ?** Non. Un paragraphe n'est jamais coupé, et un chapitre est envoyé
d'un seul bloc quand il tient dans la taille maximale (réglable dans *Options avancées*).

**Où sont mes fichiers ?** Dans `Documents/Web Novel Translator/` (bouton *Ouvrir le dossier*). Chaque
livre a son dossier : le livre d'origine (jamais modifié), le cache, le glossaire et les EPUB traduits.

**Mes livres sont-ils envoyés quelque part ?** Seul le texte à traduire part vers Anthropic, avec votre
clé. Rien d'autre ne quitte votre ordinateur.

**Un paragraphe est resté en langue d'origine.** L'application l'indique à la fin. Relancez la
traduction : seuls les paragraphes manquants sont retentés.

**Ça ne démarre pas / la page reste blanche.** Consultez le journal :
`%APPDATA%\WebNovelTranslator\app.log` (Windows), `~/Library/Application Support/WebNovelTranslator/app.log` (macOS),
`~/.config/WebNovelTranslator/app.log` (Linux).

**Comment désinstaller ?** Supprimez le programme et, si vous le souhaitez, le dossier
`Documents/Web Novel Translator` ainsi que la clé dans *Réglages* → *Supprimer la clé*.
