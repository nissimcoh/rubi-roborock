# Roadmap

| Priority | Improvement | Done when |
| --- | --- | --- |
| 1 | Reliable run summary | Each run shows what was cleaned and what was cancelled. If a room report is missing, Rubi keeps the last verified clean time and explains what is known about the run. |
| 2 | Map after each run | History shows the path or area covered in a run, when the robot provides it, and the map is checked to belong to that run. |
| 3 | Clean around the dining table | Draw a zone on the map and save it in a routine. Before release, verify the coordinate system, the active map and cancel behaviour on a Saros 20. |
| 4 | Recovery after disconnects | Test waking from sleep, a failure between vacuuming and mopping, and commands sent from two phones at once. The app shows whether an action finished, was interrupted or is still waiting. |

## Inspiration

- The [Home Assistant Roborock integration](https://www.home-assistant.io/integrations/roborock/) exposes selectable map layers, including the cleaned area.
- [Valetudo](https://valetudo.cloud/pages/usage/capabilities-overview/#zonecleaningcapability) supports cleaning a zone drawn on the map. For Rubi, the idea is to save that zone under a name you can start from your phone.
