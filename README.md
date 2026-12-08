# projet-App-Mobile

## Génération audio du backend

La musique est générée en ligne par le Space public MusicGen de Hugging Face.
L'endpoint actuellement publié génère des segments instrumentaux de 15 secondes;
le mixeur les boucle ou les coupe pour les adapter à la voix. Le Space gratuit
peut être en file d'attente et son quota est limité. MusicGen est sous licence
CC-BY-NC 4.0 : cette intégration convient au prototype universitaire non
commercial, pas à une utilisation commerciale.

FFmpeg doit être installé sur la machine qui exécute le backend. Il n'est pas
installé sur le desktop actuel; l'installation et la validation du mixage MP3
sont à faire sur le laptop de présentation. Pour un chemin personnalisé, définir
`FFMPEG_PATH` dans `backend/.env`. Les paramètres sont documentés dans
`backend/.env.example`.

Après avoir généré la voix, appeler `POST /ads/{id}/generate-audio`, puis
consulter `GET /ads/{id}/status`. La réponse indique l'état et les erreurs de
génération; la lecture et le téléchargement seront ajoutés à l'étape Studio.