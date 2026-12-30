# Landing page

The page is `docs/index.html` (GitHub Pages, branch `main`, folder `/docs`). It is based on the free template
Landwind by Themesberg (MIT licence, see `docs/LANDWIND-LICENSE.txt`). Font: Poppins (SIL Open Font License).

Change the text directly in `docs/index.html`. Only if you use new style classes, build the style file again:

```
cd website
npx tailwindcss@3 -c tailwind.config.js -i input.css -o ../docs/output.css --minify
```
