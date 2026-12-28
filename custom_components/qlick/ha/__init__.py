"""The only code that calls Home Assistant's internal helpers.

These helpers (scripts, triggers, registries, storage, panel) are internal Home
Assistant code, not a published interface. If a release changes a signature, this
package is the place to fix it. Each module covers one of them:

    scripts     validating action lists, and building and running their Scripts
    triggers    validating triggers and attaching them
    references  finding what triggers and scripts refer to that is not there
    hair        the trigger source for HAIR, read from the registries
    offers      reading what the devices offer that a button can do
    power       reading whether a device is on
    media       reading and selecting the input of a media player
    storage     the Store that keeps the configuration
    devices     showing a remote as a device
    frontend    the panel, its files and the sidebar icon

The rest of Qlick receives what it needs from here, so it can be tested without
Home Assistant.
"""
