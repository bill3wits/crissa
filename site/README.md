# Public landing pages

These four pages are the public Crissa landing copy for the 2.0.1 release:

- `index.html` — `https://crissa.ai/`
- `labs/index.html` — `https://crissa.ai/labs/`
- `community/index.html` — `https://crissa.ai/community/`
- `box/index.html` — `https://crissa.ai/box/`

`site.css` is the stylesheet those pages already use.

## Where the live site is served

This repository does not deploy the website. On 30 December 2026 the live pages were served by `zoeyos-site.service` on `127.0.0.1:8204`, through the Cloudflare tunnel named `zoeyos`. `https://crissa.ai` and `https://zoeyos.dev` showed the same Crissa pages. A merge of this folder does not change that origin, the tunnel, or DNS.

`https://crissa.ai/labs` without the trailing slash returned 404 because the tunnel ingress listed `labs/$`. The origin page is `/labs/`.

`https://rockscryoutlabs.com` had no A or CNAME record for a website, and the name was not in the tunnel ingress. Pointing that domain at the technical Labs page needs a DNS record and a tunnel hostname. This folder does not make that change.

The Labs portraits `labs/bash.jpg` and `labs/lila.jpg` stay on the live origin. They are not copied here.

## What these pages say

The copy follows the public 2.0.1 README and changelog. It does not describe 2.0.2. It does not use unverified proof-sheet scores. A person Crissa does not recognise gets polite talk and no tools. ID-only is the default on every computer. The kit ships no brain weights.
