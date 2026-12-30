import asyncio
import time

# 模拟一个场景：一个用户查询了一个包包的全网价格，我们想要程序不要一个一个请求价格，同时请求，让它们自己返回价格。

# 创建event loop需要的task

async def request1():
    await asyncio.sleep(1)
    print("hello")
    
    
async def request2():
    await asyncio.sleep(2)
    print("world")
    

async def main():
    # 注册task进入event loop
    time_start = time.time()
    print(f"用户查价")
    # 先把任务注册进去
    task1 = asyncio.create_task(request1())
    task2 = asyncio.create_task(request2())
    await task1
    await task2
    # await asyncio.gather(
    # request1(),
    # request2())
    
    
    
    time_end = time.time()
    print(f"查价结束，总耗时: {time_end - time_start}")


# 开启event loop

#  loop知道要等待就应该去看看有没有其他任务可以执行，但是因为只有两个注册的task即main和request1所以event loop没有做其他的事情。我想要先把所有的任务告知event loop然后让它一个一个执行。


asyncio.run(main())

