- A daily check installs the newest `main` of every ux-* library together, so a pair that no longer fits shows before the
  pins move (`newest-mains.yml`, #272). It runs one page that uses them all, the tests of ux-compose, ux-components,
  ux-bridges, ux-behavior, ux-motion, ux-rtc and ux-space, those of ux-channel that need ux-dom, and those of ux-dom that need ux-valio.
