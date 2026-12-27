# Crowbar Cruiser: the landing page

A hobby experiment, made with AI for fun: the code, 3D models, music, pictures and sounds. Not made with AI: Adam Thomas's guitar on the song Shimmer Drop (remixed with Google Flow Music), the lettering (Big Shoulders fonts, SIL Open Font Licence) and two free Pixabay samples in the skid sounds.

Skid sound samples from Pixabay: "Rubber Tire Screech 7" by floraphonic and "Wet Squelch Impact" by Universfield.

I wanted to see what would come out, and carried on because it was fun. It is free and there is nothing to sell. The ideas are inspired by a handful of games I enjoy. It is not meant to be a copy of anyone's work. If something here looks too close to something of yours, tell me
with the feedback form on the page.

Plain HTML, CSS and JavaScript. No build step, nothing to install to run it.

    public/      the page (this is all that gets published)
    supabase/    the backend: migration, rollback, and the test of its rules
    tools/       release.ps1, which puts a new version out
    tests/       checks for the page

## Look at it on this computer

    python -m http.server 8765 --bind 127.0.0.1 --directory public

Then open http://127.0.0.1:8765. With `config.js` empty it shows "First version coming soon".

## The one file to edit: public/config.js

`repo` (public releases repository, "owner/name"), `supabaseUrl`, `supabaseKey` (publishable or anon key only; the
page refuses a secret key).

The promo is not in there: it is `public/video/promo-<version>.mp4`, and the page only shows it when that version is the one
to download.

## Backend (Supabase, shared project)

Everything is in a schema called `rr`. Nothing outside `rr` is created, changed or granted.

1. Run `supabase/migrations/0001_rr.sql`, then `0002_visitors.sql`, once each, in the project's SQL editor. The first stops if `rr` already exists.
2. **The one setting the project needs:** add `rr` to the exposed schemas (Project Settings, Data API, Exposed
   schemas). Keep the ones already there.
3. Put the project address and publishable key in `config.js`.

Do not use `supabase db push` for this: a shared project has its own migration history.

**Moving to another project:** run the same migration there, add `rr` to its exposed schemas, change the two lines in
`config.js`. Feedback and votes do not move by themselves; export `rr.feedback` and `rr.votes` first if wanted.

**Rollback:** first take `rr` out of the exposed schemas (an exposed schema that does not exist can stop the whole
project's API loading), then run `supabase/rollback/rollback_rr.sql`. It deletes the feedback and votes.

**Day to day**, in the table editor, schema `rr`: read `feedback`; in `ideas` add rows to vote on, set `status` to
`done` and write `done_note` for "You asked, we did", or `hidden` to take one off the page.

## A new release

The line at the top of this file credits the two skid samples. If the sounds in a build change, change that line too.

    tools\release.ps1 -Apk <file.apk> -NotesFile <notes.txt> -Videos <folder>

Every release has: the game, the 12 videos made from that same version (promo-60s, promo-30s, spoiler-1 to 8, credits, credits-shimmer-drop),
new pictures on the page, what's new, known faults and what it was tested on, credits and licences. The tool refuses if a
video is missing, and puts the promo on the page as `public/video/promo-<version>.mp4`.

That is a dry run. Add `-Publish` to really do it. Keep the signing key the same for ever: a different key will not
install over the last one, and players lose their save if they uninstall.

## Publishing the page

Make a public repository whose root is the contents of this folder except `INVENTORY.md` (working notes that name other
games), set Pages to "GitHub Actions", and push.

## Tests

    node --test tests/unit.test.js
    python tests/browser_test.py              Python with Playwright, and Chrome or Edge already installed
    python tests/mutants.py                   breaks a copy of the page on purpose; every break must be caught
    python supabase/tests/run_rules_test.py   PostgreSQL's programs; add --mutants to check the test itself
