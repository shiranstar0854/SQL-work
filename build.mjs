import {mkdirSync, copyFileSync} from "node:fs";

// Publish only browser assets. Course answers and Python stay in the functions.
mkdirSync("public",{recursive:true});
for (const file of ["index.html","mark.svg","atlas.svg","app.css","app.js",
                    "home.css","home.js","reviews.js","prediction.js","tutor.css","tutor.js"]) {
  copyFileSync("实验室/"+file,"public/"+file);
}
