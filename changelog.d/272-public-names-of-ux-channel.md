- ux-compose uses only public names of ux-channel, no inner modules and no private attributes of its registry. Needs
  the ux-channel that has `registry.actions_running()` and `registry.uses_cap_host()` (#272).
