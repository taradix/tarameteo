How to contribute
=================

Thank you for thinking of contributing!


Reporting issues
----------------

Include the following information in your issue:

-   What you expected to happen.
-   What actually happened, with the full traceback if there was an
    error.
-   If possible, a `minimal reproducible example`_.
-   The versions you use, and whether the issue still happens on the
    latest code in ``main``.

.. _minimal reproducible example: https://stackoverflow.com/help/minimal-reproducible-example


Submitting patches
------------------

If there is no open issue for what you want to submit, open one for
discussion before working on a pull request.

Include the following in your patch:

-   Tests if your patch adds or changes code. Make sure they fail
    without your patch.
-   Updates to the relevant docs and docstrings.

Code is linted with `Ruff`_, which ``make check`` runs.

.. _Ruff: https://docs.astral.sh/ruff/


Setup
-----

Install:

-   `Git`_
-   `uv`_, which installs the Python version in ``.python-version``
-   ``make``
-   `Docker`_ with Compose
-   `Node.js`_, in the version in ``.nvmrc``

Clone the repository and install the environment:

.. code-block:: text

    git clone https://github.com/taradix/tarameteo.git
    cd tarameteo
    make setup

.. _Git: https://git-scm.com/downloads
.. _uv: https://docs.astral.sh/uv/getting-started/installation/
.. _Docker: https://docs.docker.com/engine/install/
.. _Node.js: https://nodejs.org/en/download


Development
-----------

Create a branch, commit as you go, and open a pull request that links
the issue it fixes with ``fixes #123``:

.. code-block:: text

    git switch -c <branch> origin/main
    git push -u origin <branch>

Run the tests and the checks before pushing:

.. code-block:: text

    make test
    make check

The integration tests start the services with Docker Compose.

The backend tests build the images from source. With
``IMAGE_TAG`` set, as in CI, they test the prebuilt
``ghcr.io/taradix/tarameteo-*`` images with that tag instead, as they will
be published. Local builds are tagged ``dev``, so this tests the images of
the last build:

.. code-block:: text

    IMAGE_TAG=dev make -C backend test


Changing the API
----------------

The backend schema in ``backend/openapi.json`` is the contract for all
clients. After changing a response model or endpoint, regenerate the
schema and the client types, and commit both:

.. code-block:: text

    make -C backend openapi
    npm --prefix frontend run openapi

``make check`` fails when either file is stale. The Android app's models
are written by hand in ``android/src/main/java/ca/taram/meteo/Api.kt``;
``make -C android test`` checks them against the schema.

Keep ``/api`` changes additive: new endpoints and new optional fields
are fine, but removing or renaming a field or endpoint breaks installed
mobile apps. Put breaking changes under a new ``/api/v2`` instead.
New enum values, such as a new sensor ``kind``, count as additive, so
clients must ignore values they don't recognise.

The same rule holds for the JSON that sensors publish on
``tarameteo/weather/<sensor>/event``, even more strictly: flashed sensors are never
updated, so the backend must keep accepting every payload they send.
That holds for topics too: sensors flashed before the ``tarameteo/``
prefix publish on ``weather/<sensor>/event`` and read
``firmware/<board>``, so the broker, the consumer and the manifest
publisher keep those as well.
New fields must be optional. ``tests/unit/test_readings.py`` holds
copies of the firmware payloads; update them when the firmware changes.


Building the Android app
------------------------

The app in ``android`` builds with Gradle, and takes the Maps key as a
property:

.. code-block:: text

    cd android
    ./gradlew assembleDebug -PmapsApiKey=<key>

Without it the sensor list still works but the map stays blank. Put
``mapsApiKey=<key>`` in ``~/.gradle/gradle.properties`` to stop passing
it. ``make -C android test check`` runs the unit tests and lint.

Push alerts need a Firebase project, which can be the Google project the
Maps key already belongs to. Its ``android/google-services.json`` is
committed: the file ships inside every APK, so it is not a secret. A
build without it warns and simply has no alerts. The backend sends
through the same project: set ``FCM_CREDENTIALS`` to the base64 of a
service-account JSON, as ``.env.example`` describes.

An app alert belongs to the install rather than to a person, since the
app has no accounts: its FCM registration token is the only name the
alert has. That makes the token a password, so it travels in an
``X-Push-Token`` header, never in a URL or a log. The app follows the
token when FCM replaces it, but reinstalling the app or clearing its
data loses the alerts it had.


Upgrading the database
----------------------

Generate an upgrade script under ``backend/alembic/versions`` with the
``api`` service:

.. code-block:: text

    docker compose run -u $(id -u):$(id -g) -v $(pwd)/backend/alembic:/app/alembic --build api \
      bash -c "alembic upgrade head && alembic revision --autogenerate -m '<message>'"

Read more about `Alembic <https://alembic.sqlalchemy.org/en/latest/>`__.
