// SPDX-License-Identifier: GPL-3.0-or-later
//! Inline session metadata on the shared Broker; native actions need adapters.
pub fn attach_status(
    vfs: &mut trames_vfs::Vfs,
    config: &trames_distro::environment::Manifest,
) -> std::io::Result<()> {
    let broker = trames_bridge::Broker::default();
    let mut info = trames_distro::environment::control_info(
        config,
        &trames_distro::environment::Grant::default(),
        "linux",
    );
    // The Linux product's window/exec paths do not implement Broker requests.
    // Report the connected API, independent of configured host declarations.
    for capability in info["capabilities"].as_object_mut().unwrap().values_mut() {
        capability["supported"] = false.into();
    }
    broker
        .describe(info)
        .map_err(|errno| std::io::Error::from_raw_os_error(errno as i32))?;
    vfs.attach_bridge(broker);
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    fn session_info_preserves_identity_without_exposing_unimplemented_actions() {
        use trames_vfs::{Errno, Vfs, AT_FDCWD};
        let mut config = trames_distro::environment::Manifest::default();
        config.environment.name = "native-test".into();
        config.environment.uuid = "00112233-4455-4677-8899-aabbccddeeff".into();
        config.interop.host_exec.enabled = true;
        config.interop.files.enabled = true;
        let mut vfs = Vfs::default();
        vfs.set_runtime_info(1, Default::default());
        super::attach_status(&mut vfs, &config).unwrap();
        let fd = vfs
            .open_at(AT_FDCWD, b"/dev/trames/info", 2 | 0x800, 0)
            .unwrap();
        vfs.write(
            fd,
            br#"{"version":1,"id":1,"method":"session.info","params":{}}
"#,
        )
        .unwrap();
        assert_eq!(vfs.poll(fd, 1), 1);
        let reply: serde_json::Value =
            serde_json::from_slice(&vfs.read(fd, 65536).unwrap()).unwrap();
        let info = &reply["result"];
        assert_eq!(info["platform"], "linux");
        assert_eq!(info["environment"]["name"], config.environment.name);
        assert_eq!(info["environment"]["uuid"], config.environment.uuid);
        for capability in info["capabilities"].as_object().unwrap().values() {
            assert_eq!(capability["allowed"], false);
            assert_eq!(capability["supported"], false);
        }
        for channel in trames_bridge::Channel::ALL {
            if channel != trames_bridge::Channel::Info {
                let path = format!("/dev/trames/{}", channel.name());
                assert_eq!(vfs.stat_at(AT_FDCWD, path.as_bytes()), Err(Errno(2)));
            }
        }
        vfs.write(
            fd,
            br#"{"version":1,"id":2,"method":"host.exec","params":{}}
"#,
        )
        .unwrap();
        let reply: serde_json::Value =
            serde_json::from_slice(&vfs.read(fd, 65536).unwrap()).unwrap();
        assert_eq!(reply["error"]["code"], "permission_denied");
    }
}
