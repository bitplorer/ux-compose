- Several apps in one process, each with its own secret: a button is signed for the app whose page or action shows it. It was signed
  for the app started last, so the buttons of the others got the answer 401. Outside of both, `bind(cart.add)` knows its app;
  `bind("cart.add")` with more than one app is an error now.
