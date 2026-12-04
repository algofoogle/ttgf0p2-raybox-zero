#!/usr/bin/bash

# Sets up a 3x4 tmux grid.

cat <<EOH
I'm about to create a 3x4 grid of shell windows in tmux.
Before doing this, you should shrink your terminal font a few points,
else you'll probably get columns instead of a grid.
To navigate between tmux windows, use CTRL+B and then arrow keys.
Note that CTRL+B times out after a couple of seconds.
You can access other tmux commands by doing CTRL+B and then typing, say:
  :kill<TAB>
That is, the colon goes into command mode, you can start typing a command,
and press the TAB key to see auto-complete options.
NOTE: Closing the whole terminal window without properly shutting down
tmux will probably leave tmux running in the background. To exit tmux,
you can do:
  :kill-session
...and to kill off individual panes, you can do:
  :killp
  
EOH
read -r -p "Press ENTER when you're ready to continue, or otherwise CTRL+C..."
tmux new-session \;   split-window -h \; split-window -h \; split-window -h \;  split-window -h \;  split-window -h \; select-layout even-horizontal \; split-window -h \; split-window -h \; split-window -h \; split-window -h \; split-window -h \; select-layout even-horizontal \; split-window -h \; select-layout tiled \;
