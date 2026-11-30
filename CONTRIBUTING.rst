How to contribute
=================

Thank you for thinking of contributing!


Reporting issues
----------------

Include the following information in your post:

-   Describe what you expected to happen.
-   If possible, include a `minimal reproducible example`_ to help us
    identify the issue. This also helps check that the issue is not with
    your own code.
-   Describe what actually happened. Include the full traceback if there
    was an exception.
-   List your Python and other versions. If possible, check if this
    issue is already fixed in the latest releases or the latest code in
    the repository.

.. _minimal reproducible example: https://stackoverflow.com/help/minimal-reproducible-example


Submitting patches
------------------

If there is not an open issue for what you want to submit, prefer
opening one for discussion before working on a PR. You can work on any
issue that doesn't have an open PR linked to it or a maintainer assigned
to it. These show up in the sidebar. No need to ask if you can work on
an issue that interests you.

Include the following in your patch:

-   Use `Black`_ to format your code. This and other tools will run
    automatically if you install `pre-commit`_ using the instructions
    below.
-   Include tests if your patch adds or changes code. Make sure the test
    fails without your patch.
-   Update any relevant docs pages and docstrings. Docs pages and
    docstrings should be wrapped at 72 characters.
-   Add an entry in ``CHANGES.rst``. Use the same style as other
    entries. Also include ``.. versionchanged::`` inline changelogs in
    relevant docstrings.

.. _Black: https://black.readthedocs.io
.. _pre-commit: https://pre-commit.com


Setting up
----------

-   Download and install:

    - `Git`_
    - `Miniconda`_ - Check the box "Add to PATH environment variable"

-   Install dependencies with ``conda``:

    .. code-block:: text

        > conda install --channel=conda-forge make poetry

-   Make sure you have a `GitHub account`_.
-   Configure git with your `username`_ and `email`_.

    .. code-block:: text

        > git config --global user.name "<your full name>""
        > git config --global user.email <your email address>

-   `Generate new token (classic)`_

    - Expiration: No expiration
    - Permissions: "repo" and "workflow"

-   Configure git with your token:

    .. code-block:: text

        > git config --global credential.helper manager
        > git clone https://github.com/taradix/tarameteo
        Cloning into 'tarameteo'...

    - Select "manager"
    - Check "Always use this from now on" and press "Select"
    - Sign in with token and paste your token

-   Change into the ``tarameteo`` directory:

    .. code-block:: text

        > cd tarameteo

-   Create a virtualenv. The project runs on the Python version in
    ``.python-version``, the one the backend image uses, and uv downloads
    it if needed. With pyenv, its shim also reads that file: run
    ``uv self update`` for a uv that knows the version, or
    ``pyenv install`` it. The frontend uses the Node version in ``.nvmrc``,
    which npm doesn't install: run ``nvm install``, or use fnm.

    .. code-block:: text

        > make setup

.. _git: https://git-scm.com/download/win
.. _miniconda: https://repo.anaconda.com/miniconda/Miniconda3-latest-Windows-x86_64.exe
.. _username: https://docs.github.com/en/github/using-git/setting-your-username-in-git
.. _email: https://docs.github.com/en/github/setting-up-and-managing-your-github-user-account/setting-your-commit-email-address
.. _GitHub account: https://github.com/join
.. _Generate new token (classic): https://github.com/settings/tokens
.. _Clone: https://docs.github.com/en/github/getting-started-with-github/fork-a-repo#step-2-create-a-local-clone-of-your-fork


Starting to code
----------------

-   Create a branch to identify the issue you would like to work on.

    .. code-block:: text

        > git fetch origin
        > git checkout -b <your branch name> origin/main

-   Using your favorite editor, make your changes,
    `committing as you go`_.
-   Include tests that cover any code changes you make. Make sure the
    test fails without your patch. Run the tests as described below.
-   Push your commits to your branch on GitHub and
    `create a pull request`_. Link to the issue being addressed with
    ``fixes #123`` in the pull request.

    .. code-block:: text

        > git push origin <your branch name>

.. _committing as you go: https://afraid-to-commit.readthedocs.io/en/latest/git/commandlinegit.html#commit-your-changes
.. _create a pull request: https://docs.github.com/en/github/collaborating-with-issues-and-pull-requests/creating-a-pull-request


Running the tests
-----------------

Run the basic test suite with pytest:

.. code-block:: text

    > make test

The backend tests build the images from source with ``compose.dev.yml``
and reload code changes. With
``IMAGE_TAG`` set, as in CI, they test the prebuilt
``ghcr.io/taradix/tarameteo-*`` images with that tag instead, as they will
be published. Local builds are tagged ``dev``, so this tests the images of
the last build:

.. code-block:: text

    > IMAGE_TAG=dev make -C backend test


Checking the syntax
-------------------

Check syntax with ``black`` and ``ruff``:

.. code-block:: text

    > poetry install --with check
    > make check


Building the docs
-----------------

Build the docs in the ``docs`` directory using Sphinx:

.. code-block:: text

    > poetry install --with docs
    > make docs

Update the apidoc when adding new modules:

.. code-block:: text

    > sphinx-apidoc --force --implicit-namespaces -o docs tarameteo

Open ``build/html/index.html`` in your browser to view the docs.

Read more about `Sphinx <https://www.sphinx-doc.org/en/stable/>`__.


Changing the API
----------------

The backend schema in ``backend/openapi.json`` is the contract for all
clients. After changing a response model or endpoint, regenerate the
schema and the client types, and commit both:

.. code-block:: text

    > make -C backend openapi
    > npm --prefix frontend run openapi

``make check`` fails when either file is stale. The Android app's models
are written by hand in ``android/src/main/java/ca/taram/meteo/Api.kt``;
``make -C android test`` checks them against the schema.

Keep ``/api`` changes additive: new endpoints and new optional fields
are fine, but removing or renaming a field or endpoint breaks installed
mobile apps. Put breaking changes under a new ``/api/v2`` instead.
New enum values, such as a new sensor ``kind``, count as additive, so
clients must ignore values they don't recognise.

The same rule holds for the JSON that sensors publish on
``weather/<sensor>/event``, even more strictly: flashed sensors are never
updated, so the backend must keep accepting every payload they send.
New fields must be optional. ``tests/unit/test_readings.py`` holds
copies of the firmware payloads; update them when the firmware changes.


Building the Android app
------------------------

The app in ``android`` builds with Gradle, and takes the Maps key as a
property:

.. code-block:: text

    > cd android
    > ./gradlew assembleDebug -PmapsApiKey=<key>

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

Auto-generate up upgrade scripts under the ``alembic/versions`` directory
using a service like ``api``:

.. code-block:: text

    > docker compose -f compose.yml -f compose.test.yml -f compose.dev.yml run -u $(id -u):$(id -g) -v $(pwd)/backend/alembic:/app/alembic --build api \
      bash -c "alembic upgrade head && alembic revision --autogenerate -m 'my message'"

Read more about `Alembic <https://alembic.sqlalchemy.org/en/latest/>`__.
