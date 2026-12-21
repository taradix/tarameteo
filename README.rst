TaraMeteo
=========

.. image:: https://github.com/taradix/tarameteo/actions/workflows/test.yml/badge.svg
   :target: https://github.com/taradix/tarameteo/actions/workflows/test.yml
   :alt: Test
.. image:: https://img.shields.io/github/v/release/taradix/tarameteo?filter=firmware-v*&sort=date
   :target: https://github.com/taradix/tarameteo/releases?q=firmware-v&expanded=true
   :alt: Firmware release
.. image:: https://img.shields.io/github/v/release/taradix/tarameteo?filter=android-v*&sort=date
   :target: https://github.com/taradix/tarameteo/releases?q=android-v&expanded=true
   :alt: Android release

Weather stations with firmware and Android app.

Setup
-----

Copy ``.env.example`` to ``.env`` and fill in the values:

.. code-block:: text

    cp .env.example .env

Issue the first certificate, as described in `taracert
<https://github.com/taradix/taracert#first-certificate>`_.

Deploy:

.. code-block:: text

    make deploy

Backups
-------

`Borgmatic <https://torsion.org/borgmatic/>`_ backs up the weather readings
(``influx backup``), the alerts database, uploaded firmware, and the CA's key
and issued certificates. Without the CA key, every sensor needs a new
certificate.

It backs up before every upgrade, before the API migrates the database, and
every night at ``BORGMATIC_HOUR`` (01:00 by default) in ``TZ``, to the
``borgmatic-repository`` volume and, in production, to two other hosts. It
keeps archives for 7 days, 4 weeks and 6 months. They're encrypted with
``BORG_PASSPHRASE``, so keep a copy of it, and of ``.env``, somewhere safe.

To restore the alerts database and firmware, run this, then restart the api:

.. code-block:: text

    docker compose exec borgmatic borgmatic restore --archive latest
    docker compose exec borgmatic sh -c 'cd / && borgmatic extract --archive latest --path backup/alert-data'

To restore the weather readings, which replaces all of InfluxDB's data:

.. code-block:: text

    docker compose exec borgmatic sh -c 'cd / && borgmatic extract --archive latest --path backup/influxdb'
    docker compose exec borgmatic sh -c 'influx restore --host http://tarameteo-influxdb:8086 --token "$INFLUX_TOKEN" --full /backup/influxdb'

The CA's volumes are mounted read-only, so extract them elsewhere and copy
them back by hand:

.. code-block:: text

    docker compose exec borgmatic borgmatic extract --archive latest --path backup/ca-tls --path backup/ca-issued --destination /tmp/restore

Provision a new sensor
----------------------

Every sensor runs the same firmware; its identity lives in the nvs
partition. On a new board, flash the firmware, then give it an identity::

    export PKI_API_TOKEN=<FACTORY_TOKEN>
    make -C firmware factory PORT=<serial_port>

This derives the sensor ID from the board's MAC (like ``tm-3f9a1c``), issues
a never-expiring client certificate for it and writes the certificate, key,
CA and a BLE passkey into NVS. Write the printed ID and passkey on the sticker.

On first boot, the sensor enters **provisioning mode**: it advertises its ID
over Bluetooth for 5 minutes. Pair with the passkey from the sticker, then
enter WiFi credentials, a name and the sensor location in the TaraMeteo app.
The sensor saves them once it has joined the WiFi; if it can't, it reports
the error and waits for another try.

To move a sensor to a new network, power-cycle it: every power-on opens
provisioning mode for 2 minutes, then the sensor carries on with its saved
settings. Without the app, ``station.py setup`` does the same from a
computer; run ``uv run python scripts/station.py --help`` in ``firmware``.

To shelve a sensor or give it away, power-cycle it and pick **Reset a
station** in the app (or run ``station.py reset <id>``). It forgets its
WiFi, name, location and server, keeps its identity, and stays asleep until
it is powered on again, when it waits to be set up like a new one. The
backend keeps its past readings, and it drops off the map 90 days after its
last one.

Flash a sensor
--------------

To update the firmware, flash the app only; NVS keeps the identity and WiFi
settings::

    make -C firmware flash PORT=<serial_port>

Never erase the chip (``pio run -t erase``) or move the nvs partition in
``firmware/partitions.csv``: both lose the identity, and the board then needs
a new one from ``make factory``.

To monitor serial output::

    make -C firmware monitor PORT=<serial_port>

``PORT`` is optional for both; PlatformIO picks the board when only one is
plugged in.

The targets build for the XIAO ESP32-C3; add ``ENV=esp32s3`` to ``make``
for the XIAO ESP32-S3.

A build without ``FIRMWARE_VERSION`` is ``dev``, which never updates itself.
To put a sensor on automatic updates, flash it with a release version::

    make -C firmware flash FIRMWARE_VERSION=<version>

Merging a change under ``firmware/`` into main, once the tests pass, builds
both boards, attaches the images to a ``firmware-v<version>`` GitHub release
and uploads them to the backend. Renovate updates wait for the next merge or a
manual run of the ``firmware-release`` workflow. At their next wake,
sensors with auto-update on (the default, under Advanced settings in the app)
install it, and go back to the previous image if it fails before its first
reading.

Sensors only install a release signed by the key in
``firmware/firmware-signing.pub.pem``, so the backend alone can't push
firmware. The workflow signs with the private key, the ``FIRMWARE_SIGNING_KEY``
secret of the ``firmware-release`` environment. To make the pair, keep the
private key offline and back it up: without it, sensors only update over USB::

    openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out firmware-signing.pem
    openssl pkey -in firmware-signing.pem -pubout -out firmware/firmware-signing.pub.pem

Install the app
---------------

Merging a change under ``android/`` into main, once the tests pass, builds a
signed APK and bundle, attaches them to an ``android-v<version>`` GitHub
release and sends the bundle to Google Play closed testing; Renovate updates
wait, as for the firmware. Download the APK on the phone to sideload it. With the phone
on USB debugging, ``make -C android install`` installs a debug build instead,
and ``make -C android uninstall`` uninstalls it.

``make -C android release`` builds the APK and the Play bundle locally. It
signs them only when ``releaseKeystore``, ``releaseKeystorePassword``,
``releaseKeyAlias`` and ``releaseKeyPassword`` are set, and the map needs
``mapsApiKey``; put them in ``~/.gradle/gradle.properties``.

Wire a sensor
-------------

This configuration uses the
`Seeed Studio XIAO ESP32-C3 <https://wiki.seeedstudio.com/XIAO_ESP32C3_Getting_Started/>`_
and the
`Adafruit BME280 Sensor <https://www.adafruit.com/product/2652>`_
in I²C mode.
The XIAO ESP32-S3 wires the same way: its SDA and SCL pads sit in the same
place.

+----------------------+---------------------------+------------------------------+
| BME280 Pin           | XIAO ESP32-C3 Pin         | Description                  |
+======================+===========================+==============================+
|                      | 5V                        | 3xAA Battery pack (+)        |
+----------------------+---------------------------+------------------------------+
| GND                  | GND                       | 3xAA Battery pack (-)        |
+----------------------+---------------------------+------------------------------+
| VIN                  | 3V3                       | Power supply (3.3V)          |
+----------------------+---------------------------+------------------------------+
| SCK                  | SCL (I²C Clock)           | Clock line                   |
+----------------------+---------------------------+------------------------------+
| SDI                  | SDA (I²C Data)            | Data line                    |
+----------------------+---------------------------+------------------------------+


Contributing
------------

See `how to contribute <https://github.com/taradix/.github/blob/main/docs/CONTRIBUTING.md>`_.
