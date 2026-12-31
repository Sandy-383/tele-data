# Put the lap server on Cloudflare (once, by the admin)

Needs a free account at https://dash.cloudflare.com/sign-up and Node.js.
In the dashboard, open **R2** and switch it on. Then, in this folder:

    npm install
    npx wrangler login
    npx wrangler r2 bucket create ams2-laps
    python make_keys.py YourName Friend1 Friend2 Friend3 Friend4
    npx wrangler deploy
    Get-Content driver_keys.json | npx wrangler secret put DRIVER_KEYS

`deploy` prints the server address (https://ams2-telemetry.<something>.workers.dev).
Give each friend that address and **their own** key from driver_keys.txt.

To add or remove a driver, edit driver_keys.json and run the last command again.
