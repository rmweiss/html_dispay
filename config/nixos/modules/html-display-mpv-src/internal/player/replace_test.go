package player

import (
 "errors"
 "os"
 "path/filepath"
 "sync"
 "testing"
 "time"
)

// A shell child is enough to exercise process-group termination and wait
// behavior without requiring a live Wayland session or an MPV executable.
func fakeLongPlayer(t *testing.T)string{
 t.Helper()
 file:=filepath.Join(t.TempDir(),"fake-mpv")
 if err:=os.WriteFile(file,[]byte("#!/bin/sh\nexec sleep 60\n"),0700);err!=nil{t.Fatal(err)}
 return file
}
func TestReplacementWaitsForPreviousExit(t *testing.T){
 c:=New(fakeLongPlayer(t),nil,nil,nil)
 defer c.Close()
 first:="https://example.com/first.mp4"
 second:="https://example.com/second.mp4"
 if _,err:=c.Play(first);err!=nil{t.Fatal(err)}
 c.mu.Lock();old:=c.cmd.Process.Pid;done:=c.done;c.mu.Unlock()
 if _,err:=c.Play(second);err!=nil{t.Fatal(err)}
 c.mu.Lock();newPID:=c.cmd.Process.Pid;c.mu.Unlock()
 if old==newPID{t.Fatal("replacement reused old process")}
 select{case <-done:default:t.Fatal("replacement started before old process exited")}
 if s:=c.Snapshot();s.Source!=second||s.State!="starting"{t.Fatalf("wrong replacement state: %+v",s)}
}
func TestReplaceFalsePreservesVideo(t *testing.T){
 c:=New(fakeLongPlayer(t),nil,nil,nil)
 defer c.Close()
 first:="https://example.com/first.mp4"
 if _,err:=c.Play(first);err!=nil{t.Fatal(err)}
 _,err:=c.PlayWithReplace("https://example.com/second.mp4",false)
 if !errors.Is(err,ErrBusy){t.Fatalf("expected busy, got %v",err)}
 if s:=c.Snapshot();s.Source!=first{t.Fatalf("active video changed: %+v",s)}
}
func TestInvalidReplacementDoesNotStopVideo(t *testing.T){
 c:=New(fakeLongPlayer(t),nil,nil,nil)
 defer c.Close()
 first:="https://example.com/first.mp4"
 if _,err:=c.Play(first);err!=nil{t.Fatal(err)}
 if _,err:=c.Play("file:///etc/passwd");err==nil{t.Fatal("expected validation error")}
 if s:=c.Snapshot();s.Source!=first||s.State=="stopping"{t.Fatalf("active video was interrupted: %+v",s)}
}
func TestConcurrentReplacementsAreSerialized(t *testing.T){
 c:=New(fakeLongPlayer(t),nil,nil,nil)
 defer c.Close()
 if _,err:=c.Play("https://example.com/first.mp4");err!=nil{t.Fatal(err)}
 var wg sync.WaitGroup
 errs:=make(chan error,2)
 for _,url:=range []string{"https://example.com/second.mp4","https://example.com/third.mp4"}{
  wg.Add(1)
  go func(source string){defer wg.Done();_,err:=c.Play(source);errs<-err}(url)
 }
 wg.Wait()
 close(errs)
 for err:=range errs{if err!=nil{t.Fatalf("concurrent replacement failed: %v",err)}}
 if s:=c.Snapshot();s.Source!="https://example.com/second.mp4"&&s.Source!="https://example.com/third.mp4"{t.Fatalf("unexpected final state: %+v",s)}
 // Allow fake subprocess cleanup to be reaped before test teardown.
 if err:=c.Stop();err!=nil{t.Fatal(err)}
 deadline:=time.Now().Add(3*time.Second)
 for time.Now().Before(deadline){if c.Snapshot().State=="idle"{return};time.Sleep(20*time.Millisecond)}
 t.Fatalf("stop did not finish: %+v",c.Snapshot())
}
