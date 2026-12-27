//! No leftover processes: a job object that ends the brain, and whatever the
//! brain started, when this program ends in any way (a crash, or the Task
//! Manager too). Windows closes the last handle of the job then, and
//! KILL_ON_JOB_CLOSE ends every process in it. A process in the job cannot
//! leave it: breakaway is not allowed.

use std::os::windows::io::AsRawHandle;
use std::process::Child;

use windows::Win32::Foundation::{CloseHandle, HANDLE};
use windows::Win32::System::JobObjects::{
    AssignProcessToJobObject, CreateJobObjectW, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JobObjectExtendedLimitInformation, SetInformationJobObject,
};

/// Dropping it ends every process in it.
pub struct Job(HANDLE);

// SAFETY: a job handle is a process-wide kernel handle; any thread may use or close it.
unsafe impl Send for Job {}
unsafe impl Sync for Job {}

impl Job {
    /// A job with `child` in it. The child was started a moment ago; what it
    /// starts from now on is in the job as well.
    pub fn around(child: &Child) -> Result<Job, String> {
        let err = |what: &'static str| move |e: windows::core::Error| format!("job object: {what}: {e}");
        // SAFETY: an unnamed job this struct owns; the limits struct outlives
        // the call, and the child's handle is open while `child` is borrowed.
        unsafe {
            let job = Job(CreateJobObjectW(None, None).map_err(err("create"))?);
            let mut limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
            limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            SetInformationJobObject(
                job.0,
                JobObjectExtendedLimitInformation,
                (&raw const limits).cast(),
                size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            )
            .map_err(err("limits"))?;
            AssignProcessToJobObject(job.0, HANDLE(child.as_raw_handle())).map_err(err("assign"))?;
            Ok(job)
        }
    }
}

impl Drop for Job {
    fn drop(&mut self) {
        // SAFETY: the handle came from CreateJobObjectW and is closed once.
        unsafe {
            let _ = CloseHandle(self.0);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::process::{Command, Stdio};
    use std::time::{Duration, Instant};

    /// Runs on Windows only: a child that would wait a minute ends with the job.
    #[test]
    fn dropping_the_job_ends_the_child() {
        let mut child = Command::new("ping")
            .args(["-n", "60", "127.0.0.1"])
            .stdout(Stdio::null())
            .spawn()
            .unwrap();
        drop(Job::around(&child).unwrap());
        let start = Instant::now();
        while child.try_wait().unwrap().is_none() {
            assert!(start.elapsed() < Duration::from_secs(5), "the child outlived its job");
            std::thread::sleep(Duration::from_millis(20));
        }
    }
}
