# ISS Race on Railway

A web client-server version of ISS Race. The game runs on Railway, and students join from any browser on any internet connection. They don't need to be on the same Wi-Fi.

## Files

| File | Purpose |
|---|---|
| `iss_race.py` | The game server and both web pages (student and instructor) |
| `railway.json` | Tells Railway how to start and health-check the game |
| `requirements.txt` | Marks this as a Python app (there's nothing to install) |
| `.python-version` | Selects Python 3.12 |

## One-time setup (about 10 minutes)

1. **Put the files on GitHub.** Create a new repository (it can be private) at github.com and upload all four files to its top level. `.python-version` starts with a dot. If you can't see it, you can leave it out.
2. **Create the Railway project.** Sign in at railway.com and choose the Hobby plan ($5/month). Click **New Project → Deploy from GitHub repo** and pick your repository.
3. **Set your instructor password.** Open the service, go to **Variables**, and add:
   - `HOST_KEY`: a long private password, for example `orbit-falcon-7731`
   - `CLASS_CODE` (optional): a short code students must type to join, for example `ISS5`. This keeps random visitors out.
4. **Get a web address.** Go to **Settings → Networking** and click **Generate Domain**. You'll get an address like `iss-race-production.up.railway.app`.
5. Railway redeploys automatically. Wait until the deployment shows **Active**.

## Running a class

- **Instructor dashboard:** `https://YOUR-DOMAIN.up.railway.app/host?key=YOUR_HOST_KEY`. Bookmark it, but don't share it.
- **Students open:** `https://YOUR-DOMAIN.up.railway.app`. The dashboard shows this address and the class code in large type for projecting.
- Set the year timer and max years, then click **START GAME**.
- When the game ends, click **Download Results**. Results are kept only in memory, so download them before starting a new game.
- **New Game (reset)** clears everything for the next class. Students on old pages return to the join screen.

## Good to know

- **The game lives in memory.** A redeploy (for example after you edit the code on GitHub) or a server restart ends the current game, so don't push changes during class. Keep the service at 1 replica, which is the default.
- **Cost:** this small server uses very little memory or CPU, so it should stay within the $5 of usage included with the Hobby plan.
- **Running locally still works:** `python iss_race.py` on your own computer behaves like the original same-network version.
- **To edit the game** (cards, parts, CEO rules), change the CONFIG / DATA section of `iss_race.py` on GitHub. Railway redeploys it automatically.
