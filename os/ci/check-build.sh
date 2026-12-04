#!/usr/bin/bash
# Throwaway image path (package 21). It builds this checkout's image into the
# runner's local storage and checks the result. This script receives no registry
# credentials; nothing is pushed, signed or published.
set -euo pipefail
mode=${1-}
if [[ $mode == bench || $mode == bench-pass ]]; then
    if [[ ${GITHUB_ACTIONS-}/${RUNNER_ENVIRONMENT-}/${GITHUB_JOB-} != true/github-hosted/check-build ]]; then
        echo 'Bench requires the hosted check-build job' >&2
        exit 2
    fi
fi
if [[ $mode == deskflow || $mode == deskflow-pass ]]; then
    if [[ ${GITHUB_ACTIONS-}/${RUNNER_ENVIRONMENT-}/${GITHUB_JOB-} != true/github-hosted/check-build ]]; then
        echo 'Deskflow requires the hosted check-build job' >&2
        exit 2
    fi
fi
base=$(jq -r .reference os/manifest/base.json)
mkdir -p evidence
case $mode in
    resolve|resolve-deskflow-stable)
        # Package 311: what labwc's build needs today, found on its own locked fedora:44. check-resolve.sh turns
        # this into a candidate lock. A failure here is reported there and does not stop the other resolutions.
        labwc_base=$(jq -r .base.reference os/labwc/labwc.lock.json)
        sudo podman pull "$labwc_base"
        sudo podman run --rm --network=host -v "$PWD/os/labwc:/tmp/aresos-labwc:ro" -v "$PWD/evidence:/evidence" \
            --entrypoint /usr/bin/bash "$labwc_base" /tmp/aresos-labwc/resolve-download.sh \
            "$(jq -r .source.url os/labwc/labwc.lock.json)" "$(jq -r .source.sha256 os/labwc/labwc.lock.json)" \
            /evidence/labwc-resolved || echo 'labwc resolve-download.sh failed; see evidence/resolve/labwc.txt'
        # Inventory and resolve inside the pinned base only; no build.
        sudo podman pull "$base"
        sudo podman run --rm --network=host -v "$PWD/os:/tmp/aresos:ro" -v "$PWD/evidence:/evidence" \
            --entrypoint /usr/bin/bash "$base" /tmp/aresos/ci/check-resolve.sh "$mode"
        # Package 23: the mod jar must build to the same bytes twice.
        bash os/ci/build-mod.sh --twice
        ;;
    bench|control|deskflow|build)
        # Only the read-only check job builds from source. Release callers
        # prepare the pinned mod context in a separate authenticated step.
        kind=release
        if [[ ${GITHUB_JOB-} == check-build ]]; then kind=throwaway; fi
        echo "ARESOS_BUILD_KIND $kind"
        test ! -e os/minecraft/aresos.jar
        revision=$(git rev-parse HEAD)
        mod_args=()
        if [[ $kind == release ]]; then
            mod_receipt=$(python3 -I -B os/mod_store.py log "$revision")
            read -r _ mod_hash _ <<< "$mod_receipt"
            mod_context=$PWD/.work/mod-pull/files
            python3 -I -B os/mod_store.py verify "$mod_context" "$mod_hash"
            mod_identity=$(python3 -I -B os/mod_store.py identity "$revision")
            mod_args=(--build-context "mod-store-input=$mod_context" --build-arg "ARESOS_MOD_IDENTITY=$mod_identity")
        fi
        bash os/ci/pull-package-store.sh check
        # check_build=control (package 18c, B2) builds and checks the same image,
        # then puts the Control test layer on top of the CI layer and makes its
        # disk; the workflow's next step boots it (control-pass, below). Its
        # fixture servers start first, so a broken fixture stops the run before
        # the build; the workflow stops them after the pass, also on a failure.
        if [[ $mode == control ]]; then
            bash os/ci/control/runner.sh start
        fi
        date +%s > evidence/build-start-time.txt
        df -B1 / > evidence/runner-disk-before.txt
        sudo podman build --pull=missing --format=oci --build-arg "ARESOS_SOURCE_REVISION=$revision" \
            --build-arg "ARESOS_BUILD_KIND=$kind" "${mod_args[@]}" \
            --tag localhost/aresos:check --file os/Containerfile os 2>&1 | tee evidence/build.log
        grep -E "^MOD_SOURCE $revision [0-9a-f]{64}\$" evidence/build.log
        if [[ $kind == release ]]; then
            if grep -E '^MOD_JAR_BUILT( |$)' evidence/build.log; then
                echo 'Release build log contains MOD_JAR_BUILT; use the prebuilt mod stage' >&2
                exit 1
            fi
            grep -Fx "$mod_receipt" evidence/build.log ||
                { echo 'Release build log is missing the pinned MOD_JAR_PREBUILT receipt' >&2; exit 1; }
            grep -Fx "MOD_JAR_PINNED $mod_hash" evidence/build.log ||
                { echo 'Release build log is missing MOD_JAR_PINNED for the prebuilt jar' >&2; exit 1; }
        else
            grep -E "^MOD_JAR_BUILT [0-9a-f]{64} from $revision\$" evidence/build.log
            unpinned=$(grep -E '^MOD_JAR_UNPINNED pin [0-9a-f]{64}, built [0-9a-f]{64} ' evidence/build.log || true)
            if [[ -n $unpinned ]]; then
                python3 -I -B os/mod_store.py check-source "$revision"
                echo "::warning title=Mod jar is not its pin::$unpinned"
            else
                grep -Ex 'MOD_JAR_PINNED [0-9a-f]{64}' evidence/build.log
            fi
        fi
        locked_count=$(jq -er '.packages | length | select(. > 0)' os/packages.lock.json)
        grep -Ex "LOCKED_RPMS_CHECKED $locked_count files, all signed by [0-9a-f]{40} kind=$kind" evidence/build.log ||
            { echo "Build log is missing LOCKED_RPMS_CHECKED for $locked_count files and kind=$kind" >&2; exit 1; }
        grep -E '^LOCKED_RPM_TRANSACTION ' evidence/build.log ||
            { echo 'Build log is missing LOCKED_RPM_TRANSACTION' >&2; exit 1; }
        if [[ $kind == release ]]; then
            grep -E '^DESKFLOW_STABLE_RECEIPT ' evidence/build.log ||
                { echo 'Release build log is missing DESKFLOW_STABLE_RECEIPT' >&2; exit 1; }
        fi
        date +%s > evidence/build-end-time.txt
        sudo podman image inspect localhost/aresos:check > evidence/image-inspect.json
        bash os/ci/check-image.sh localhost/aresos:check "$kind"
        python3 -B os/ci/control/chrome_image.py build-log evidence/image/checks.txt evidence/build.log \
            | tee evidence/image/control-chrome-build-log.txt
        if [[ $mode == deskflow ]]; then
            read -r portal_pin _ < os/manifest/input-portal.sha256
            grep -Fx "INPUT_PORTAL_INSTALLED $portal_pin" evidence/image/checks.txt
            echo "DESKFLOW_BACKEND_PIN_MATCHED $portal_pin"
        elif [[ $mode == bench ]]; then
            bash os/ci/bench/build.sh
            exit 0
        fi
        # Boot both guardian scenarios on fresh overlays of the same disk. The
        # guest policy checks polkit for the daily account's real active
        # session (os/tests/guest.sh), then recovery login and the power key.
        sudo modprobe nbd max_part=8
        sudo podman tag localhost/aresos:check localhost/aresos:ci
        sudo podman build --format=oci --tag localhost/aresos:vm --file os/ci/overlay/Containerfile .
        disk_image=localhost/aresos:vm
        if [[ $mode == control ]]; then
            bash os/ci/control/runner.sh layer
            disk_image=localhost/aresos:control
        elif [[ $mode == deskflow ]]; then
            sudo podman build --format=oci --tag localhost/aresos:deskflow --file os/ci/deskflow/Containerfile . \
                2>&1 | tee evidence/deskflow-layer.log
            disk_image=localhost/aresos:deskflow
        fi
        python3 os/ci/prepare-disk.py
        mkdir -p vm-work/output
        builder=$(jq -r .builder os/manifest/base.json)
        sudo podman run --rm --privileged --security-opt label=type:unconfined_t \
            -v "$PWD/vm-work/config.toml:/config.toml:ro" \
            -v "$PWD/vm-work/output:/output" \
            -v /var/lib/containers/storage:/var/lib/containers/storage \
            "$builder" --type raw --rootfs btrfs --use-librepo=True "$disk_image"
        sudo chmod -R a+rX vm-work/output
        if [[ $mode == control ]]; then
            echo CHECK_BUILD_CONTROL_DISK_READY
        elif [[ $mode == deskflow ]]; then
            echo CHECK_BUILD_DESKFLOW_DISK_READY
        else
            sudo -E env ARESOS_VM_PASS=1 python3 os/ci/vm.py
            grep -q ARESOS_ACTIVE_SESSION_POLKIT_PASSED evidence/vm-pass-1/policy-result.json
            grep -q CONSOLE_KEYMAP_PASSED evidence/vm-pass-1/console-keymap-result.json
            sudo -E env ARESOS_VM_PASS=2 python3 os/ci/vm.py
            if [[ $mode == build && $kind == throwaway ]]; then
                sudo -E env ARESOS_VM_PASS=3 python3 os/ci/vm.py
            fi
            echo CHECK_BUILD_VM_PASSED
        fi
        ;;
    bench-pass)
        if [[ ! -w /dev/kvm && -c /dev/kvm ]]; then
            sudo chgrp "$(id -g)" /dev/kvm
            sudo chmod g+rw /dev/kvm
        fi
        exec python3 -B os/ci/bench/driver.py
        ;;
    control-pass)
        # check_build=control's own workflow step with its own time limit, so
        # the build step keeps its limit for every mode: boot the disk the
        # control build made, once, and run the Control checks.
        test -d vm-work/output
        revision=$(git rev-parse HEAD)
        sudo -E env "ARESOS_REVISION=$revision" python3 os/ci/control/control_vm.py
        echo CHECK_BUILD_CONTROL_PASSED
        ;;
    control-chrome-pass)
        # Brief 18c-b, item 5: check_build=control's second VM step with its own time limit. The same disk with a
        # fresh overlay: Chrome's checks in his session, with the pass's one reboot (control_vm.py chrome).
        test -d vm-work/output
        sudo -E python3 os/ci/control/control_vm.py chrome
        echo CHECK_BUILD_CONTROL_CHROME_PASSED
        ;;
    deskflow-pass)
        test -d vm-work/output
        sudo -E python3 -B os/ci/deskflow/deskflow_vm.py
        echo CHECK_BUILD_DESKFLOW_PASSED
        ;;
    *)
        echo "Unknown check-build mode: '$mode' (expected resolve, resolve-deskflow-stable, build, bench, bench-pass, control, control-pass, control-chrome-pass, deskflow or deskflow-pass)" >&2
        exit 2
        ;;
esac
df -B1 / > evidence/runner-disk-after.txt
