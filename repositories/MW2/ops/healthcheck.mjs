try{const response=await fetch(`http://127.0.0.1:${process.env.PORT??3000}/ready`,{signal:AbortSignal.timeout(8000)});process.exit(response.ok?0:1);}catch{process.exit(1);}
