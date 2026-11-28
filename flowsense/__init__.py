"""FlowSense AI — Traffic Management & Accident Alert System.

DevDynamos competition build.
Modules:
  config     - paths and global settings
  detector   - pre-trained vehicle/accident vision analysis (YOLOv4-tiny / fallback)
  traffic    - synthetic city road network, congestion colouring and detour engine
  emergency  - hospital / ambulance / police dispatch state machine + live units
"""

__version__ = "1.0.0"
__team__ = "DevDynamos"
