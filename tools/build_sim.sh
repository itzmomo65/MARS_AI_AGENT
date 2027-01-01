# Rebuilds mars/workspace/sim.js. Needs Node: npm i avr8js@0.21.2 esbuild, then run from the project folder.
npx esbuild tools/simsrc.js --bundle --minify --format=iife --global-name=Sim --outfile=mars/workspace/sim.js \
  --banner:js="/* Includes avr8js 0.21.2, Copyright (c) 2019-2025 Uri Shaked, MIT licence: see AVR8JS-LICENSE. */"
# The 3D test bench also needs: npm i three@0.180.0
npx esbuild tools/benchsrc.js --bundle --minify --format=iife --global-name=Bench --outfile=mars/workspace/bench.js \
  --banner:js="/* Includes avr8js 0.21.2 (c) 2019-2025 Uri Shaked and three.js 0.180.0 (c) 2010-2025 three.js authors, MIT licence: see AVR8JS-LICENSE and THREE-LICENSE. */"
# The 3D blueprint
npx esbuild tools/sheet3dsrc.js --bundle --minify --format=iife --global-name=Sheet3D --outfile=mars/workspace/sheet3d.js \
  --banner:js="/* Includes three.js 0.180.0 (c) 2010-2025 three.js authors, MIT licence: see THREE-LICENSE. */"
