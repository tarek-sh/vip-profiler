# Landing page

The page is `docs/index.html` (GitHub Pages, branch `main`, folder `/docs`).

Change the text directly in `docs/index.html`. Only if you use new style classes, build the style file again:

```
cd source/website
npx tailwindcss@3 -c tailwind.config.js -i input.css -o ../../docs/output.css --minify
```
