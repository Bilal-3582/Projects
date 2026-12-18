"""Integration tests against an isolated, temporary HTTP server and database."""
import tempfile, threading, unittest, http.client, re
from pathlib import Path
from urllib.parse import urlencode
import app

class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        app.DATA=Path(cls.tmp.name); app.DB=app.DATA/"test.db"; app.init()
        with app.db() as c:
            for role in app.ROLES:
                salt="ab"*16
                c.execute("INSERT INTO users VALUES(?,?,?,?)",(role,role,salt,app.digest("ExampleTestingOnly!",salt)))
        cls.srv=app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler); cls.srv.secure=False
        cls.thread=threading.Thread(target=cls.srv.serve_forever,daemon=True); cls.thread.start()
        cls.port=cls.srv.server_port

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close(); cls.thread.join(); cls.tmp.cleanup()
    def req(self,method,path,data=None,cookie=""):
        c=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        headers={"Cookie":cookie}
        if data is not None: headers["Content-Type"]="application/x-www-form-urlencoded"
        c.request(method,path,urlencode(data) if data is not None else None,headers)
        r=c.getresponse(); result=(r.status,dict(r.getheaders()),r.read().decode()); c.close(); return result
    def login(self,role):
        s,h,_=self.req("POST","/login",{"username":role,"password":"ExampleTestingOnly!"})
        self.assertEqual(s,303)
        cookie=h["Set-Cookie"].split(";")[0]
        page=self.req("GET","/",cookie=cookie)[2]
        csrf=re.search('name="csrf" value="([^"]+)"',page).group(1)
        return cookie,csrf
    def test_entire_workflow(self):
        it,ic=self.login("it_support"); sec,sc=self.login("infosec"); infra,fc=self.login("infra_security")
        payload={"category":"Firewall / network access","requester":"Test <script>alert(1)</script>","department":"IT","service":"Internal app","reason":"Business requirement"}
        self.assertEqual(self.req("GET","/new",cookie=sec)[0],403)
        self.assertEqual(self.req("POST","/new",{**payload,"csrf":sc},sec)[0],403)
        self.assertEqual(self.req("POST","/new",{**payload,"csrf":"bad"},it)[0],403)
        for verdict in ("approved","rejected"):
            s,h,_=self.req("POST","/new",{**payload,"csrf":ic},it); self.assertEqual(s,303)
            path=h["Location"]
            self.assertIn("Pending InfoSec",self.req("GET",path,cookie=sec)[2])
            self.assertNotIn("<script>alert(1)</script>",self.req("GET",path,cookie=it)[2])
            self.assertEqual(self.req("POST",path+"/review",{"csrf":ic,"decision":verdict,"note":"No"},it)[0],403)
            self.assertEqual(self.req("POST",path+"/complete",{"csrf":fc,"note":"Premature","confirmed":"yes"},infra)[0],409)
            self.assertEqual(self.req("POST",path+"/review",{"csrf":sc,"decision":verdict,"note":""},sec)[0],400)
            self.assertEqual(self.req("POST",path+"/review",{"csrf":sc,"decision":verdict,"note":"Reviewed"},sec)[0],303)
            self.assertEqual(self.req("POST",path+"/review",{"csrf":sc,"decision":verdict,"note":"Repeat"},sec)[0],409)
            self.assertIn("Enable access" if verdict=="approved" else "Disable / deny access",self.req("GET",path,cookie=infra)[2])
            self.assertEqual(self.req("POST",path+"/complete",{"csrf":sc,"note":"No","confirmed":"yes"},sec)[0],403)
            self.assertEqual(self.req("POST",path+"/complete",{"csrf":fc,"note":"No confirmation"},infra)[0],400)
            self.assertEqual(self.req("POST",path+"/complete",{"csrf":fc,"note":"Implemented and verified","confirmed":"yes"},infra)[0],303)
            self.assertEqual(self.req("POST",path+"/complete",{"csrf":fc,"note":"Repeat","confirmed":"yes"},infra)[0],409)
            page=self.req("GET",path,cookie=it)[2]; self.assertIn("Completed",page); self.assertIn("Implemented and verified",page)
            with app.db() as c:
                t=c.execute("SELECT * FROM tickets WHERE id=?",(int(path.split("/")[-1]),)).fetchone()
                self.assertEqual(t["decision"],verdict); self.assertEqual(t["status"],"completed")
                self.assertEqual(c.execute("SELECT count(*) FROM audit WHERE ticket_id=?",(t["id"],)).fetchone()[0],3)
        self.assertIn("approved",self.req("GET","/export",cookie=it)[2])
        self.assertEqual(self.req("GET","/",cookie="")[0],303)
        self.assertEqual(self.req("POST","/logout",{"csrf":ic},it)[0],303)
        self.assertEqual(self.req("GET","/",cookie=it)[0],303)
if __name__=="__main__": unittest.main()
