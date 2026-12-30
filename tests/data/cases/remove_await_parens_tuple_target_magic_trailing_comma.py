async def main():
    first_result, second_result = await (client.fetch_the_first_and_second_results_from_the_server)
    first_result, second_result = (await (client.fetch_first_and_second_results_from_the_server(arg)))


# output


async def main():
    first_result, second_result = await (
        client.fetch_the_first_and_second_results_from_the_server
    )
    first_result, second_result = await (
        client.fetch_first_and_second_results_from_the_server(arg)
    )
